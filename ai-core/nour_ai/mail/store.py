"""The local copy of the mailbox (SQLite), so reading, searching and the assistant work offline."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .account import DATA_HOME

DB = DATA_HOME / "nour" / "mail.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  account TEXT NOT NULL,
  folder TEXT NOT NULL,
  uid INTEGER NOT NULL,
  message_id TEXT, refs TEXT,
  subject TEXT, sender TEXT, sender_email TEXT,
  recipients TEXT, cc TEXT,
  date REAL, body TEXT, attachments TEXT,
  is_list INTEGER DEFAULT 0, invite INTEGER DEFAULT 0,
  seen INTEGER DEFAULT 0,
  category TEXT, priority INTEGER, summary TEXT,
  UNIQUE(account, folder, uid)
);
CREATE INDEX IF NOT EXISTS messages_date ON messages(account, folder, date DESC);
"""


class Store:
    def __init__(self, path: Path = DB):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def known(self, account: str, folder: str) -> set[int]:
        with self.lock:
            return {r[0] for r in self.db.execute("SELECT uid FROM messages WHERE account=? AND folder=?",
                                                  (account, folder))}

    def add(self, account: str, folder: str, msgs: list[dict]) -> int:
        with self.lock, self.db:
            n = 0
            for m in msgs:
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO messages (account, folder, uid, message_id, refs, subject, sender, sender_email,"
                    " recipients, cc, date, body, attachments, is_list, invite, seen, category, priority, summary)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (account, folder, m["uid"], m.get("message_id"), m.get("references"), m.get("subject"),
                     m.get("sender"), m.get("sender_email"), json.dumps(m.get("to", []), ensure_ascii=False),
                     json.dumps(m.get("cc", []), ensure_ascii=False), m.get("date"), m.get("body"),
                     json.dumps(m.get("attachments", []), ensure_ascii=False), int(bool(m.get("list"))),
                     int(bool(m.get("invite"))), int(bool(m.get("seen"))), m.get("category"), m.get("priority"),
                     m.get("summary")))
                n += cur.rowcount
            return n

    @staticmethod
    def _row(r: sqlite3.Row, full: bool = False) -> dict:
        d = {k: r[k] for k in ("id", "folder", "uid", "subject", "sender", "sender_email", "date", "seen",
                               "category", "priority", "summary", "invite")}
        d["seen"], d["invite"] = bool(d["seen"]), bool(d["invite"])
        d["attachments"] = json.loads(r["attachments"] or "[]")
        body = r["body"] or ""
        if full:
            d.update(body=body, to=json.loads(r["recipients"] or "[]"), cc=json.loads(r["cc"] or "[]"),
                     message_id=r["message_id"], references=r["refs"])
        else:
            d["snippet"] = " ".join(body.split())[:180]
        return d

    def list(self, account: str, folder: str = "INBOX", category: str | None = None, query: str = "",
             limit: int = 100) -> list[dict]:
        sql = "SELECT * FROM messages WHERE account=? AND folder=?"
        args: list = [account, folder]
        if category:
            sql += " AND category=?"
            args.append(category)
        if query:
            sql += " AND (subject LIKE ? OR sender LIKE ? OR sender_email LIKE ? OR body LIKE ?)"
            args += [f"%{query}%"] * 4
        sql += " ORDER BY date DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            return [self._row(r) for r in self.db.execute(sql, args)]

    def get(self, account: str, mid: int) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM messages WHERE account=? AND id=?", (account, mid)).fetchone()
        return self._row(r, full=True) if r else None

    def untriaged(self, account: str, limit: int = 10) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM messages WHERE account=? AND folder='INBOX' AND category IS NULL"
                                   " ORDER BY date DESC LIMIT ?", (account, limit)).fetchall()
        return [self._row(r, full=True) | {"list": bool(r["is_list"])} for r in rows]

    def set_triage(self, mid: int, category: str, priority: int, summary: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE messages SET category=?, priority=?, summary=? WHERE id=?",
                            (category, priority, summary, mid))

    def set_seen(self, mid: int) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE messages SET seen=1 WHERE id=?", (mid,))

    def counts(self, account: str) -> dict:
        with self.lock:
            unread = self.db.execute("SELECT COUNT(*) FROM messages WHERE account=? AND folder='INBOX' AND seen=0",
                                     (account,)).fetchone()[0]
            cats = dict(self.db.execute("SELECT category, COUNT(*) FROM messages WHERE account=? AND folder='INBOX'"
                                        " AND seen=0 AND category IS NOT NULL GROUP BY category", (account,)).fetchall())
            pending = self.db.execute("SELECT COUNT(*) FROM messages WHERE account=? AND folder='INBOX'"
                                      " AND category IS NULL", (account,)).fetchone()[0]
        return {"unread": unread, "categories": cats, "untriaged": pending}

    def clear(self, account: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM messages WHERE account=?", (account,))
