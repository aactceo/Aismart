import json
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path

from nour_ai.mail import account as accmod
from nour_ai.mail import ai
from nour_ai.mail.client import MailClient, MailError, html_to_text, parse
from nour_ai.mail.service import MailService
from nour_ai.mail.store import Store
from nour_ai.providers.base import Provider, ProviderError
from nour_ai.router import Router


def raw(uid, subject, body, sender="Sara <sara@example.com>", html=False, listed=False, ics=False):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "me@example.com", subject
    m["Date"] = "Thu, 10 Dec 2026 09:00:00 +0300"
    m["Message-ID"] = f"<m{uid}@example.com>"
    if listed:
        m["List-Unsubscribe"] = "<mailto:off@news.example.com>"
    if html:
        m.set_content(body, subtype="html")
    else:
        m.set_content(body)
    if ics:
        m.add_attachment(b"BEGIN:VCALENDAR", maintype="text", subtype="calendar", filename="invite.ics")
    return m.as_bytes()


class FakeIMAP:
    boxes = {}
    stored = []
    password = "app-pass"

    def __init__(self, host, port):
        self.host = host

    def login(self, user, pw):
        import imaplib
        if pw != self.password:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def select(self, folder, readonly=False):
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        msgs = self.boxes
        if cmd == "SEARCH":
            return "OK", [b" ".join(str(u).encode() for u in sorted(msgs))]
        if cmd == "FETCH":
            u = int(args[0])
            seen = b"\\Seen" if u == 1 else b""
            return "OK", [(f"{u} (UID {u} FLAGS (".encode() + seen + b") BODY[] {1}", msgs[u]), b")"]
        if cmd == "STORE":
            FakeIMAP.stored.append(args)
            return "OK", []

    def logout(self):
        pass


class FakeSMTP:
    sent = []

    def login(self, user, pw):
        import smtplib
        if pw != FakeIMAP.password:
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


def client(acc, pw):
    return MailClient(acc, pw, imap_factory=FakeIMAP, smtp_factory=FakeSMTP)


class Local(Provider):
    name, is_local = "local:test", True

    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.prompts = reply, fail, []

    def available(self):
        return True

    def chat(self, messages, system=None):
        self.prompts.append(messages[-1]["content"])
        if self.fail:
            raise ProviderError("down")
        return self.reply(messages[-1]["content"]) if callable(self.reply) else self.reply


class MailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        FakeIMAP.boxes = {1: raw(1, "Old note", "Hello"), 2: raw(2, "Invoice 77", "<p>Amount <b>120</b> JOD</p><script>x()</script>", html=True),
                          3: raw(3, "Weekly news", "news", listed=True), 4: raw(4, "Team sync", "see invite", ics=True)}
        FakeIMAP.stored, FakeSMTP.sent = [], []
        self.local = Local(reply=lambda p: '{"category": "billing", "priority": 1, "summary": "فاتورة بقيمة 120"}')
        self.router = Router("prefer_local", self.local, [], lambda: False)
        self.svc = MailService(self.router, self.local, store=Store(self.tmp / "mail.db"),
                               secrets=accmod.Secrets(self.tmp / "secret.json", use_keyring=False),
                               account_path=self.tmp / "mail.toml", client_factory=client,
                               profile=lambda: {"name": "أشرف"})

    def setup_account(self):
        return self.svc.setup({"email": "me@gmail.com", "password": "app-pass"})

    def test_guess_presets_org_and_domain(self):
        acc, note = accmod.guess("x@gmail.com")
        self.assertEqual((acc.imap_host, acc.smtp_port, note), ("imap.gmail.com", 465, "app_password"))
        self.assertEqual(accmod.guess("x@outlook.com")[1], "oauth")
        self.assertEqual(accmod.guess("x@acme.jo")[0].imap_host, "imap.acme.jo")
        org = {"imap_host": "mail.gov.jo", "smtp_host": "smtp.gov.jo", "smtp_port": 587, "smtp_security": "starttls", "domain": "gov.jo"}
        acc, note = accmod.guess("a@gov.jo", org)
        self.assertEqual((acc.imap_host, acc.smtp_security, note), ("mail.gov.jo", "starttls", "organization"))
        self.assertEqual(accmod.guess("a@other.jo", org)[0].imap_host, "imap.other.jo")
        with self.assertRaises(accmod.AccountError):
            accmod.guess("not-an-address")

    def test_secret_file_is_private(self):
        s = accmod.Secrets(self.tmp / "s.json", use_keyring=False)
        s.set("a@b.co", "pw")
        self.assertEqual(s.get("a@b.co"), "pw")
        self.assertEqual((self.tmp / "s.json").stat().st_mode & 0o777, 0o600)
        s.delete("a@b.co")
        self.assertIsNone(s.get("a@b.co"))

    def test_wrong_password_is_not_saved(self):
        r = self.svc.setup({"email": "me@gmail.com", "password": "wrong"})
        self.assertEqual(r["_status"], 422)
        self.assertIn("sign-in refused", r["error"])
        self.assertEqual(r["note"], "app_password")
        self.assertFalse(self.svc.status()["configured"])

    def test_setup_sync_triage_read(self):
        self.assertTrue(self.setup_account()["configured"])
        self.assertNotIn("app-pass", (self.tmp / "mail.toml").read_text())
        r = self.svc.sync()
        self.assertEqual(r["added"], 4)
        self.assertEqual(self.svc.sync()["added"], 0)  # already known
        msgs = {m["subject"]: m for m in self.svc.list({})["messages"]}
        self.assertEqual(msgs["Weekly news"]["category"], "newsletter")  # rules, no model
        self.assertEqual(msgs["Team sync"]["category"], "meeting")
        self.assertTrue(msgs["Team sync"]["invite"])
        self.assertTrue(msgs["Old note"]["seen"])
        self.assertIn("Amount 120 JOD", msgs["Invoice 77"]["snippet"])
        self.assertNotIn("x()", msgs["Invoice 77"]["snippet"])  # scripts dropped, text only
        t = self.svc.triage()
        self.assertEqual(t["sorted"], 2)
        self.assertEqual(len(self.local.prompts), 2)  # only the two the rules could not sort
        self.assertEqual(t["untriaged"], 0)
        billing = self.svc.list({"category": "billing"})["messages"]
        self.assertEqual(billing[0]["summary"], "فاتورة بقيمة 120")
        full = self.svc.message({"id": msgs["Invoice 77"]["id"]})["message"]
        self.assertIn("120", full["body"])
        self.assertEqual(self.svc.list({"query": "Invoice"})["messages"][0]["seen"], True)

    def test_triage_falls_back_to_rules_when_model_fails(self):
        r = ai.triage({"subject": "فاتورة الكهرباء", "body": "المبلغ المستحق"}, Local(fail=True))
        self.assertEqual(r["category"], "billing")

    def test_send_reply_threads(self):
        self.setup_account()
        self.svc.sync()
        orig = self.svc.list({"query": "Invoice"})["messages"][0]
        r = self.svc.send({"to": "sara@example.com", "subject": "Re: Invoice 77", "body": "شكراً", "reply_to": orig["id"]})
        self.assertTrue(r["sent"])
        m = FakeSMTP.sent[0]
        self.assertEqual(m["In-Reply-To"], "<m2@example.com>")
        self.assertEqual(m["To"], "sara@example.com")
        self.assertIn("me@gmail.com", m["From"])
        self.assertEqual(self.svc.send({"to": "bad address", "subject": "x", "body": "y"})["_status"], 400)
        self.assertEqual(self.svc.send({"to": "a@b.co", "subject": "x", "body": " "})["_status"], 400)

    def test_assistant_actions(self):
        self.setup_account()
        self.svc.sync()
        mid = self.svc.list({"query": "Invoice"})["messages"][0]["id"]
        self.local.reply = '{"subject": "", "body": "مرحباً سارة، تم استلام الفاتورة. أشرف"}'
        r = self.svc.assist({"action": "reply", "id": mid, "instruction": "أكد الاستلام"})
        self.assertEqual(r["subject"], "Re: Invoice 77")
        self.assertIn("أكد الاستلام", self.local.prompts[-1])
        self.assertIn("أشرف", self.local.prompts[-1])  # the writer's name from the profile
        self.assertTrue(r["local"])
        self.local.reply = 'Sure: {"tasks": [{"task": "pay 120 JOD", "due": "2026-12-20"}]}'
        self.assertEqual(self.svc.assist({"action": "tasks", "id": mid})["tasks"][0]["task"], "pay 120 JOD")
        self.local.reply = '{"to": "team@acme.jo", "subject": "اجتماع", "body": "..."}'
        self.assertEqual(self.svc.assist({"action": "compose", "instruction": "ادعُ الفريق"})["to"], "team@acme.jo")
        self.assertEqual(self.svc.assist({"action": "hack"})["_status"], 400)

    def test_parse_and_html(self):
        m = parse(raw(9, "مرحبا", "<ul><li>بند</li></ul>", html=True))
        self.assertEqual(m["subject"], "مرحبا")
        self.assertIn("• بند", m["body"])
        self.assertEqual(html_to_text("<style>p{}</style><p>a</p><p>b</p>"), "a\n\nb")


if __name__ == "__main__":
    unittest.main()
