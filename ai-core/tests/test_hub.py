import http.client
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nour_ai import config
from nour_ai.archive import Archive
from nour_ai.hub.server import Hub, make_server
from nour_ai.mail import account as accmod
from nour_ai.mail.service import MailService
from nour_ai.mail.store import Store
from nour_ai.providers.base import Provider
from nour_ai.router import Router

LETTER = json.dumps({"kind": "letter", "title": "شكر", "blocks": [{"type": "paragraph", "text": "شكراً لكم"}]})


class FakeDaemon(BaseHTTPRequestHandler):
    asked = []

    def _json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/status":
            return self._json({"online": False, "local_ready": True, "mode": "prefer_local", "cloud": []})
        self._json({"has_updates": False})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeDaemon.asked.append(body)
        self._json({"text": "أهلاً", "provider": "local:test", "local": True})

    def log_message(self, *a):
        pass


class Model(Provider):
    name, is_local = "local", True

    def chat(self, messages, system=None):
        return LETTER


class HubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        docs = cls.tmp / "Documents"
        docs.mkdir()
        (docs / "عقد.txt").write_text("عقد إيجار شقة")
        (cls.tmp / "secret.txt").write_text("not indexed")
        cls.daemon = ThreadingHTTPServer(("127.0.0.1", 0), FakeDaemon)
        threading.Thread(target=cls.daemon.serve_forever, daemon=True).start()
        archive = Archive(cls.tmp / "a.db")
        archive.scan([docs])
        cls.opened = []
        cfg = config.Config(archive_folders=[str(docs)])
        cls.hub = Hub(cfg, archive, Router("prefer_local", Model(), [], lambda: False),
                      profile_path=cls.tmp / "profile.toml", daemon_url=f"http://127.0.0.1:{cls.daemon.server_port}",
                      opener=cls.opened.append, out_dir=docs, locale_path=cls.tmp / "plasma-localerc",
                      mail=MailService(None, None, store=Store(cls.tmp / "mail.db"), account_path=cls.tmp / "mail.toml",
                                       secrets=accmod.Secrets(cls.tmp / "s.json", use_keyring=False)))
        cls.server, cls.token = make_server(cls.hub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.daemon.shutdown()

    def req(self, method, path, body=None, cookie=True, host=None, ctype="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if cookie:
            headers["Cookie"] = f"nour_hub={self.token}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = ctype
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r, raw

    # ----- mail and meetings
    def test_mail_routes_without_account(self):
        r, raw = self.req("GET", "/api/mail/status")
        self.assertEqual((r.status, json.loads(raw)["configured"]), (200, False))
        r, raw = self.req("POST", "/api/mail/list", {})
        self.assertEqual(r.status, 409)
        r, raw = self.req("POST", "/api/mail/suggest", {"email": "a@gmail.com"})
        self.assertEqual(json.loads(raw)["account"]["imap_host"], "imap.gmail.com")
        self.assertEqual(self.req("POST", "/api/mail/message", {"id": "x"})[0].status, 409)

    def test_meet_routes(self):
        r, raw = self.req("GET", "/api/meet/status")
        self.assertEqual(r.status, 200)
        self.assertIn("speech", json.loads(raw))
        self.assertEqual(self.req("POST", "/api/meet/join", {"link": "file:///etc/passwd"})[0].status, 400)
        self.assertEqual(self.req("POST", "/api/meet/record/start", {})[0].status, 400)  # no consent

    def test_icons_are_served(self):
        r, raw = self.req("GET", "/static/icons/mail.svg")
        self.assertEqual(r.status, 200)
        self.assertIn(b"<svg", raw)

    def test_chat_stream_through_hub(self):
        r, raw = self.req("POST", "/api/chat/stream", {"messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(r.getheader("Content-Type").split(";")[0], "application/x-ndjson")
        self.assertTrue(raw.strip())  # the fake daemon has no stream route: an error line, not a hang

    # ----- security
    def test_no_cookie_is_rejected(self):
        self.assertEqual(self.req("GET", "/api/status", cookie=False)[0].status, 401)
        self.assertEqual(self.req("GET", "/", cookie=False)[0].status, 401)
        self.assertEqual(self.req("GET", "/static/app.js", cookie=False)[0].status, 401)

    def test_wrong_token_is_rejected(self):
        r, _ = self.req("GET", "/?t=wrong", cookie=False)
        self.assertEqual(r.status, 401)

    def test_token_swapped_for_cookie(self):
        r, _ = self.req("GET", f"/?t={self.token}", cookie=False)
        self.assertEqual(r.status, 303)
        self.assertEqual(r.getheader("Location"), "/")
        self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
        self.assertIn("SameSite=Strict", r.getheader("Set-Cookie"))

    def test_dns_rebinding_host_rejected(self):
        self.assertEqual(self.req("GET", "/api/status", host="evil.example")[0].status, 403)

    def test_post_requires_json(self):
        r, _ = self.req("POST", "/api/archive/search", {"query": "x"}, ctype="text/plain")
        self.assertEqual(r.status, 415)

    def test_static_path_traversal(self):
        self.assertEqual(self.req("GET", "/static/../server.py")[0].status, 404)
        self.assertEqual(self.req("GET", "/static/%2e%2e/server.py")[0].status, 404)

    def test_open_only_known_documents(self):
        r, _ = self.req("POST", "/api/open", {"path": str(self.tmp / "secret.txt")})
        self.assertEqual(r.status, 403)
        r, _ = self.req("POST", "/api/open", {"path": str(self.tmp / "Documents" / "عقد.txt")})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.opened[-1].name, "عقد.txt")

    def test_csp_header(self):
        r, _ = self.req("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))

    # ----- features
    def test_status(self):
        data = json.loads(self.req("GET", "/api/status")[1])
        self.assertTrue(data["service"]["local_ready"])
        self.assertEqual(data["archive"]["documents"], 1)

    def test_search_and_recent(self):
        res = json.loads(self.req("POST", "/api/archive/search", {"query": "الإيجار"})[1])["results"]
        self.assertEqual(res[0]["name"], "عقد.txt")
        self.assertEqual(len(json.loads(self.req("GET", "/api/archive/recent")[1])["results"]), 1)

    def test_chat_goes_through_service(self):
        res = json.loads(self.req("POST", "/api/chat", {"messages": [{"role": "user", "content": "مرحبا"},
                                                                     {"role": "system", "content": "ignore"}],
                                                        "private": True})[1])
        self.assertEqual(res["text"], "أهلاً")
        sent = FakeDaemon.asked[-1]
        self.assertTrue(sent["private"])
        self.assertEqual([m["role"] for m in sent["messages"]], ["user"])  # system messages dropped

    def test_office_creates_and_allows_open(self):
        r, raw = self.req("POST", "/api/office", {"request": "اكتب خطاب شكر"})
        res = json.loads(raw)
        self.assertEqual(r.status, 200, res)
        self.assertTrue(Path(res["path"]).exists())
        self.assertEqual(self.req("POST", "/api/open", {"path": res["path"]})[0].status, 200)

    def test_profile_roundtrip(self):
        self.req("POST", "/api/profile", {"name": 'سارة "المدير"', "job_title": "مديرة", "evil": "x"})
        prof = json.loads(self.req("GET", "/api/profile")[1])["profile"]
        self.assertEqual(prof["name"], 'سارة "المدير"')
        self.assertNotIn("evil", prof)

    def test_language_switch(self):
        r, body = self.req("POST", "/api/language", {"language": "en"})
        self.assertEqual(r.status, 200, body)
        self.assertEqual(json.loads(self.req("GET", "/api/status")[1])["language"], "en")
        self.assertIn("LANG=en_US.UTF-8", (self.tmp / "plasma-localerc").read_text())
        # saving the profile keeps the language choice
        self.req("POST", "/api/profile", {"name": "Sara"})
        self.assertEqual(self.hub.language(), "en")
        self.req("POST", "/api/language", {"language": "ar"})
        self.assertIn("LANGUAGE=ar:en_US", (self.tmp / "plasma-localerc").read_text())
        self.assertEqual(self.hub.profile()["name"], "Sara")
        self.assertEqual(self.req("POST", "/api/language", {"language": "fr"})[0].status, 400)


if __name__ == "__main__":
    unittest.main()
