"""Talking to the mail servers: IMAP to read, SMTP to send. Python's standard library only.
The connection factories are injectable so tests can run without a network."""
from __future__ import annotations

import imaplib
import re
import smtplib
import ssl
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, make_msgid, parsedate_to_datetime
from html.parser import HTMLParser

from .account import Account

TIMEOUT = 30


class MailError(RuntimeError):
    """A failure the user can act on: wrong password, server unreachable, refused message."""


class _Text(HTMLParser):
    """HTML mail as plain text: messages are never rendered as HTML (no remote images, no scripts)."""
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag == "li":
            self.out.append("• ")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    text = "".join(p.out)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", text).strip()


def _addr_list(value) -> list[dict]:
    return [{"name": n, "email": e} for n, e in getaddresses([str(value or "")]) if e]


def parse(raw: bytes) -> dict:
    msg = message_from_bytes(raw, policy=policy.default)
    body = ""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is not None:
        try:
            content = part.get_content()
        except (LookupError, ValueError):
            content = part.get_payload(decode=True).decode("utf-8", "replace")
        body = html_to_text(content) if part.get_content_type() == "text/html" else content.strip()
    attachments, invite = [], False
    for p in msg.walk():
        if p.get_content_type() == "text/calendar":
            invite = True
        fn = p.get_filename()
        if fn and p.get_content_disposition() in ("attachment", "inline"):
            attachments.append(fn)
            invite = invite or fn.lower().endswith(".ics")
    try:
        date = parsedate_to_datetime(msg["Date"]).timestamp() if msg["Date"] else time.time()
    except (TypeError, ValueError, IndexError):
        date = time.time()
    sender = (_addr_list(msg["From"]) or [{"name": "", "email": ""}])[0]
    return {
        "message_id": str(msg["Message-ID"] or "").strip(),
        "references": " ".join(x for x in (str(msg["References"] or ""), str(msg["Message-ID"] or "")) if x).strip(),
        "subject": str(msg["Subject"] or "").strip(),
        "sender": sender["name"], "sender_email": sender["email"].lower(),
        "to": _addr_list(msg["To"]), "cc": _addr_list(msg["Cc"]),
        "date": date, "body": body[:200_000], "attachments": attachments,
        "list": bool(msg["List-Unsubscribe"] or msg["List-Id"]), "invite": invite,
    }


_FLAGS = re.compile(rb"FLAGS \(([^)]*)\)")
_UID = re.compile(rb"UID (\d+)")


class MailClient:
    def __init__(self, account: Account, password: str, imap_factory=None, smtp_factory=None):
        self.acc = account
        self.password = password
        self.imap_factory = imap_factory or (lambda host, port: imaplib.IMAP4_SSL(
            host, port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT))
        self.smtp_factory = smtp_factory or self._smtp

    # ---------------------------------------------------------------- IMAP
    def _imap(self):
        try:
            M = self.imap_factory(self.acc.imap_host, self.acc.imap_port)
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailError(f"cannot reach {self.acc.imap_host}: {e}") from e
        try:
            M.login(self.acc.login, self.password)
        except imaplib.IMAP4.error as e:
            raise MailError(f"sign-in refused by {self.acc.imap_host}: {e}") from e
        return M

    @staticmethod
    def _close(M) -> None:
        try:
            M.logout()
        except (OSError, imaplib.IMAP4.error):
            pass

    def check(self) -> None:
        """Sign in to both servers, or raise MailError saying which one refused."""
        self._close(self._imap())
        s = self.smtp_factory()
        try:
            s.login(self.acc.login, self.password)
        except smtplib.SMTPException as e:
            raise MailError(f"sign-in refused by {self.acc.smtp_host}: {e}") from e
        finally:
            try:
                s.quit()
            except (OSError, smtplib.SMTPException):
                pass

    def fetch(self, known: set[int], folder: str = "INBOX", limit: int = 50) -> list[dict]:
        """The newest messages of a folder not in `known` (their UIDs), parsed. Reading does not
        mark them as read on the server."""
        M = self._imap()
        try:
            typ, _ = M.select(f'"{folder}"' if " " in folder else folder, readonly=True)
            if typ != "OK":
                raise MailError(f"folder {folder} not found")
            typ, data = M.uid("SEARCH", None, "ALL")
            uids = [int(u) for u in (data[0] or b"").split()][-limit:]
            out = []
            for uid in reversed(uids):
                if uid in known:
                    continue
                typ, parts = M.uid("FETCH", str(uid), "(UID FLAGS BODY.PEEK[])")
                if typ != "OK":
                    continue
                for item in parts:
                    if isinstance(item, tuple) and len(item) == 2:
                        head, raw = item
                        flags = _FLAGS.search(head)
                        m = parse(raw)
                        m["uid"] = int(_UID.search(head).group(1)) if _UID.search(head) else uid
                        m["seen"] = bool(flags and b"\\Seen" in flags.group(1))
                        out.append(m)
                        break
            return out
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailError(str(e)) from e
        finally:
            self._close(M)

    def mark_seen(self, uid: int, folder: str = "INBOX") -> None:
        M = self._imap()
        try:
            M.select(folder)
            M.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
        except (OSError, imaplib.IMAP4.error):
            pass  # only a convenience: the message stays read in Nour
        finally:
            self._close(M)

    # ---------------------------------------------------------------- SMTP
    def _smtp(self):
        ctx = ssl.create_default_context()
        try:
            if self.acc.smtp_security == "ssl":
                return smtplib.SMTP_SSL(self.acc.smtp_host, self.acc.smtp_port, context=ctx, timeout=TIMEOUT)
            s = smtplib.SMTP(self.acc.smtp_host, self.acc.smtp_port, timeout=TIMEOUT)
            s.starttls(context=ctx)
            return s
        except (OSError, smtplib.SMTPException) as e:
            raise MailError(f"cannot reach {self.acc.smtp_host}: {e}") from e

    def build(self, to: list[str], subject: str, body: str, cc: list[str] | None = None,
              in_reply_to: str = "", references: str = "") -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = formataddr((self.acc.name, self.acc.email)) if self.acc.name else self.acc.email
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        msg["Subject"] = subject
        msg["Date"] = time.strftime("%a, %d %b %Y %H:%M:%S %z")
        msg["Message-ID"] = make_msgid(domain=self.acc.domain)
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = references or in_reply_to
        msg["X-Mailer"] = "Nour Mail"
        msg.set_content(body)
        return msg

    def send(self, msg: EmailMessage) -> None:
        s = self.smtp_factory()
        try:
            s.login(self.acc.login, self.password)
            s.send_message(msg)
        except smtplib.SMTPAuthenticationError as e:
            raise MailError(f"sign-in refused by {self.acc.smtp_host}: {e}") from e
        except (OSError, smtplib.SMTPException) as e:
            raise MailError(f"the message was not sent: {e}") from e
        finally:
            try:
                s.quit()
            except (OSError, smtplib.SMTPException):
                pass
