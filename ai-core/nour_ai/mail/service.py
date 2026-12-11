"""Nour Mail as the Hub uses it: account setup, syncing, reading, sending and the assistant."""
from __future__ import annotations

import threading
from dataclasses import asdict
from pathlib import Path

from ..providers.base import ProviderError
from . import account as accmod
from . import ai
from .client import MailClient, MailError
from .store import Store

ADDR = accmod.EMAIL_RE


def _addresses(value) -> list[str]:
    if isinstance(value, list):
        items = value
    else:
        items = str(value or "").replace(";", ",").replace("،", ",").split(",")
    out = [str(a).strip() for a in items if str(a).strip()]
    bad = [a for a in out if not ADDR.match(a.split("<")[-1].rstrip(">").strip())]
    if bad:
        raise ValueError(f"invalid address: {', '.join(bad)}")
    return out


class MailService:
    def __init__(self, router, local, org: dict | None = None, store: Store | None = None,
                 secrets: accmod.Secrets | None = None, account_path: Path = accmod.ACCOUNT_FILE,
                 client_factory=MailClient, profile=lambda: {}):
        self.router = router
        self.local = local                  # sorting always runs here
        self.org = org or {}
        self._store = store
        self.secrets = secrets or accmod.Secrets()
        self.account_path = account_path
        self.client_factory = client_factory
        self.profile = profile
        self.sync_lock = threading.Lock()
        self.triage_lock = threading.Lock()

    @property
    def store(self) -> Store:
        if self._store is None:
            self._store = Store()
        return self._store

    def _account(self) -> accmod.Account:
        acc = accmod.load(self.account_path)
        if not acc:
            raise MailError("no mail account")
        return acc

    def _client(self, acc: accmod.Account | None = None) -> MailClient:
        acc = acc or self._account()
        pw = self.secrets.get(acc.email)
        if not pw:
            raise MailError("password missing: sign in again")
        return self.client_factory(acc, pw)

    # ----- account
    def status(self) -> dict:
        acc = accmod.load(self.account_path)
        if not acc:
            return {"configured": False, "org": bool(self.org.get("imap_host"))}
        return {"configured": True, "email": acc.email, "name": acc.name} | self.store.counts(acc.email)

    def suggest(self, body: dict) -> dict:
        try:
            acc, note = accmod.guess(str(body.get("email", "")), self.org)
        except accmod.AccountError as e:
            return {"error": str(e), "_status": 400}
        return {"account": asdict(acc), "note": note}

    def setup(self, body: dict) -> dict:
        email, password = str(body.get("email", "")).strip(), str(body.get("password", ""))
        if not password:
            return {"error": "password required", "_status": 400}
        try:
            acc, note = accmod.guess(email, self.org)
            for k in ("imap_host", "smtp_host", "smtp_security", "username"):
                if body.get(k):
                    setattr(acc, k, str(body[k]).strip())
            for k in ("imap_port", "smtp_port"):
                if body.get(k):
                    setattr(acc, k, int(body[k]))
            acc.name = str(body.get("name") or self.profile().get("name") or "")
            accmod.validate(acc)
        except (accmod.AccountError, ValueError) as e:
            return {"error": str(e), "_status": 400}
        try:
            self.client_factory(acc, password).check()
        except MailError as e:
            return {"error": str(e), "note": note, "_status": 422}
        accmod.save(acc, self.account_path)
        self.secrets.set(acc.email, password)
        return {"configured": True, "email": acc.email}

    def sign_out(self) -> dict:
        acc = accmod.load(self.account_path)
        if acc:
            self.secrets.delete(acc.email)
            self.store.clear(acc.email)
        accmod.remove(self.account_path)
        return {"configured": False}

    # ----- mailbox
    def sync(self, folder: str = "INBOX", limit: int = 50) -> dict:
        acc = self._account()
        if not self.sync_lock.acquire(blocking=False):
            return {"added": 0, "busy": True}
        try:
            msgs = self._client(acc).fetch(self.store.known(acc.email, folder), folder, limit)
            for m in msgs:  # rules first, so the inbox is sorted before the model has looked at it
                quick = ai.quick_category(m)
                if quick:
                    m.update(category=quick, priority=3 if quick == "newsletter" else 2)
            added = self.store.add(acc.email, folder, msgs)
        finally:
            self.sync_lock.release()
        return {"added": added} | self.store.counts(acc.email)

    def triage(self, limit: int = 8) -> dict:
        """Sort a few unsorted messages with the local model; the UI calls again while some remain."""
        acc = self._account()
        if not self.triage_lock.acquire(blocking=False):
            return {"sorted": 0, "busy": True} | self.store.counts(acc.email)
        try:
            n = 0
            for m in self.store.untriaged(acc.email, limit):
                r = ai.triage(m, self.local)
                self.store.set_triage(m["id"], r["category"], r["priority"], r["summary"])
                n += 1
        finally:
            self.triage_lock.release()
        return {"sorted": n} | self.store.counts(acc.email)

    def list(self, body: dict) -> dict:
        acc = self._account()
        cat = body.get("category") or None
        if cat and cat not in ai.CATEGORIES:
            return {"error": "unknown category", "_status": 400}
        return {"messages": self.store.list(acc.email, str(body.get("folder") or "INBOX"), cat,
                                            str(body.get("query") or "")[:200])}

    def message(self, body: dict) -> dict:
        acc = self._account()
        m = self.store.get(acc.email, int(body.get("id", 0)))
        if not m:
            return {"error": "not found", "_status": 404}
        if not m["seen"]:
            self.store.set_seen(m["id"])
            if m["folder"] == "INBOX":
                threading.Thread(target=self._mark_seen, args=(m["uid"],), daemon=True).start()
        return {"message": m}

    def _mark_seen(self, uid: int) -> None:
        try:
            self._client().mark_seen(uid)
        except MailError:
            pass

    def send(self, body: dict) -> dict:
        try:
            to = _addresses(body.get("to"))
            cc = _addresses(body.get("cc"))
        except ValueError as e:
            return {"error": str(e), "_status": 400}
        if not to:
            return {"error": "recipient required", "_status": 400}
        subject, text = str(body.get("subject", "")).strip(), str(body.get("body", ""))
        if not text.strip():
            return {"error": "message is empty", "_status": 400}
        reply_to = None
        acc = self._account()
        if body.get("reply_to"):
            reply_to = self.store.get(acc.email, int(body["reply_to"]))
        client = self._client(acc)
        msg = client.build(to, subject, text, cc, in_reply_to=(reply_to or {}).get("message_id") or "",
                           references=(reply_to or {}).get("references") or "")
        client.send(msg)
        return {"sent": True, "message_id": msg["Message-ID"]}

    def assist(self, body: dict) -> dict:
        action = body.get("action")
        if action not in ai.ACTIONS:
            return {"error": "unknown action", "_status": 400}
        msg = None
        if action not in ("compose", "improve"):
            msg = self.store.get(self._account().email, int(body.get("id", 0)))
            if not msg:
                return {"error": "not found", "_status": 404}
        try:
            return ai.assist(action, self.router, msg, str(body.get("instruction", ""))[:2000],
                             str(body.get("draft", ""))[:20000], self.profile(),
                             private=not body.get("provider"), provider=body.get("provider") or None)
        except ProviderError as e:
            return {"error": str(e), "_status": 503}


def guarded(fn):
    """Hub route wrapper: mail failures become answers the UI can show."""
    def run(hub, body):
        try:
            return fn(hub.mail, body)
        except MailError as e:
            return {"error": str(e), "_status": 502 if "no mail account" not in str(e) else 409}
        except (TypeError, ValueError) as e:
            return {"error": str(e), "_status": 400}
    return run
