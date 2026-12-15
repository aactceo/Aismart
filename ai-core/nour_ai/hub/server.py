"""Per-user local server behind the Nour Hub window.

Runs as the logged-in user (so it can read their documents) and listens on 127.0.0.1 only.
Other users on the same machine can reach that port too, so every request must carry a random
per-session secret: the window opens /?t=<secret>, the server answers with an HttpOnly cookie,
and every API call is checked against it. The Host header is checked against DNS rebinding."""
from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import os
import secrets
import shutil
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.request
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __author__, __license__, __version__, config
from ..office import assistant

log = logging.getLogger("nour.hub")
STATIC = Path(__file__).parent / "static"
COOKIE = "nour_hub"
LANGUAGES = {"ar": ("ar_SA.UTF-8", "ar:en_US"), "en": ("en_US.UTF-8", "en_US:ar")}
PLASMA_LOCALE = Path.home() / ".config" / "plasma-localerc"
MAX_BODY = 1_000_000


class Hub:
    """The application behind the API: everything is injectable for tests."""

    def __init__(self, cfg: config.Config, archive, router, profile_path: Path = assistant.PROFILE,
                 daemon_url: str | None = None, opener=None, out_dir: Path | None = None,
                 locale_path: Path | None = PLASMA_LOCALE, mail=None, meet=None,
                 key_checker=None, privileged=None):
        self.cfg = cfg
        self.archive = archive
        self.router = router
        self.profile_path = profile_path
        self.daemon = daemon_url or f"http://{cfg.api_listen}"
        self.opener = opener or self._xdg_open
        self.out_dir = out_dir
        self.locale_path = locale_path
        self.lock = threading.Lock()  # one archive operation at a time
        self.key_checker = key_checker or check_claude_key
        self.privileged = privileged or run_cloud_setup
        self.created: set[str] = set()
        from ..mail.service import MailService
        from ..meet.service import MeetService
        self.mail = mail or MailService(router, getattr(router, "local", None), cfg.mail, profile=self.profile)
        self.meet = meet or MeetService(cfg, router, docs_dir=assistant.documents_dir,
                                        on_saved=self.created.add, language=self.language)

    # ----- system service
    def _daemon(self, path: str, body: dict | None = None, timeout: float = 600) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.daemon + path, data=data, method="POST" if data else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read()) | {"_status": e.code}
            except ValueError:
                return {"error": f"HTTP {e.code}", "_status": e.code}
        except (urllib.error.URLError, OSError):
            return {"error": "service_unavailable", "_status": 503}

    # ----- API
    def status(self) -> dict:
        svc = self._daemon("/status", timeout=3)
        upd = self._daemon("/updates", timeout=3)
        with self.lock:
            stats = self.archive.stats()
        return {"version": __version__, "developer": __author__, "license": __license__, "service": svc, "updates": upd, "archive": stats,
                "profile": self.profile(), "mode": self.cfg.mode, "language": self.language()}

    def chat(self, body: dict) -> dict:
        msgs = body.get("messages")
        if not isinstance(msgs, list) or not msgs:
            return {"error": "messages required", "_status": 400}
        msgs = [{"role": m.get("role"), "content": str(m.get("content", ""))} for m in msgs[-20:]
                if m.get("role") in ("user", "assistant")]
        return self._daemon("/ask", {"messages": msgs, "private": bool(body.get("private")),
                                     "provider": body.get("provider")})

    def chat_stream(self, body: dict):
        """The answer as it is written: yields JSON-ready events from the system service."""
        from ..providers._http import post_ndjson
        from ..providers.base import ProviderError
        msgs = body.get("messages")
        if not isinstance(msgs, list) or not msgs:
            yield {"error": "messages required"}
            return
        msgs = [{"role": m.get("role"), "content": str(m.get("content", ""))} for m in msgs[-20:]
                if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
        try:
            yield from post_ndjson(self.daemon + "/ask/stream", {"messages": msgs, "private": bool(body.get("private")),
                                                                 "provider": body.get("provider")}, timeout=300)
        except ProviderError as e:
            yield {"error": "service_unavailable" if "cannot reach" in str(e) else str(e)}

    def _hit(self, h) -> dict:
        d = asdict(h)
        d["name"] = Path(h.path).name
        return d

    def search(self, body: dict) -> dict:
        q = str(body.get("query", "")).strip()
        if not q:
            return {"results": []}
        with self.lock:
            hits = self.archive.search(q, limit=int(body.get("limit", 20)), category=body.get("category") or None)
        return {"results": [self._hit(h) for h in hits]}

    def recent(self) -> dict:
        with self.lock:
            return {"results": [self._hit(h) for h in self.archive.recent(8)]}

    def archive_ask(self, body: dict) -> dict:
        from ..archive.ai import answer
        q = str(body.get("question", "")).strip()
        if not q:
            return {"error": "question required", "_status": 400}
        cloud = body.get("provider")
        with self.lock:  # only the search needs the archive; the answer can take a while
            hits = self.archive.search(q, limit=6)
        return answer(q, None, self.router, private=not cloud, provider=cloud, hits=hits)

    def scan(self) -> dict:
        folders = [Path(f) for f in self.cfg.archive_folders]
        with self.lock:
            r = self.archive.scan(folders, classify_limit=0)
        return {"added": r.added, "updated": r.updated, "removed": r.removed, "failed": len(r.failed)}

    def office(self, body: dict) -> dict:
        req = str(body.get("request", "")).strip()
        if not req:
            return {"error": "request required", "_status": 400}
        try:
            res = assistant.create(req, self.router, self.out_dir, body.get("format", "native"),
                                   private=bool(body.get("private")), provider=body.get("provider"))
        except (assistant.OfficeError, ValueError, OSError) as e:
            return {"error": str(e), "_status": 422}
        self.created.add(res["path"])
        return res

    def _read_profile_file(self) -> dict:
        try:
            with self.profile_path.open("rb") as fh:
                return tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError):
            return {}

    def _write_profile_file(self, prof: dict, ui: dict) -> None:
        lines = ["[profile]"] + [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in prof.items()]
        if ui:
            lines += ["", "[ui]"] + [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in ui.items()]
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        self.profile_path.write_text("\n".join(lines) + "\n")

    def profile(self) -> dict:
        return self._read_profile_file().get("profile", {})

    def save_profile(self, body: dict) -> dict:
        fields = ("name", "job_title", "organization", "phone", "email")
        prof = {k: str(body.get(k, "")).strip()[:200] for k in fields}
        self._write_profile_file(prof, self._read_profile_file().get("ui", {}))
        return {"profile": prof}

    def language(self) -> str:
        """The interface language: the user's choice, else the session's locale."""
        lang = self._read_profile_file().get("ui", {}).get("language")
        if lang in LANGUAGES:
            return lang
        env = os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
        return "ar" if env.startswith("ar") else "en"

    def set_language(self, body: dict) -> dict:
        lang = body.get("language")
        if lang not in LANGUAGES:
            return {"error": "language must be ar or en", "_status": 400}
        data = self._read_profile_file()
        self._write_profile_file(data.get("profile", {}), data.get("ui", {}) | {"language": lang})
        desktop = False
        if self.locale_path is not None:
            # Plasma reads this at login: the whole desktop, its apps and formats follow the choice.
            loc, languages = LANGUAGES[lang]
            self.locale_path.parent.mkdir(parents=True, exist_ok=True)
            self.locale_path.write_text(f"[Formats]\nLANG={loc}\n\n[Translations]\nLANGUAGE={languages}\n")
            desktop = True
        return {"language": lang, "desktop_changed": desktop}

    def check_updates(self) -> dict:
        return self._daemon("/updates/check", {}, timeout=300)

    def install_updates(self) -> dict:
        if not shutil.which("pkexec"):
            return {"error": "pkexec not available", "_status": 501}
        # pkexec shows the system's password prompt; the install runs as root only after approval.
        subprocess.Popen(["pkexec", "/usr/local/bin/nour", "updates", "install"])
        return {"started": True}

    def cloud_setup(self, body: dict) -> dict:
        """Settings -> Claude: check the key with Anthropic, then save it for the whole machine."""
        from ..cloudsetup import valid_key
        svc = self._daemon("/status", timeout=3)
        locked = set(svc.get("locked") or [])
        if svc.get("force_private") or locked & {"ai", "cloud", "policy", "private"}:
            return {"error": "locked", "_status": 403}
        remove = bool(body.get("remove"))
        key = "" if remove else str(body.get("key", "")).strip()
        mode = "prefer_local" if remove else ("prefer_cloud" if body.get("prefer_cloud", True) else "prefer_local")
        if not remove:
            if not valid_key(key):
                return {"error": "invalid_key_format", "_status": 400}
            problem = self.key_checker(key)
            if problem:
                return {"error": problem, "_status": 400}
        result = self.privileged({"key": key, "mode": mode})
        if result.get("error"):
            return {"error": result["error"], "_status": 500}
        # The service restarts with the new key; wait (briefly) until it answers again.
        for _ in range(30):
            st = self._daemon("/status", timeout=2)
            if not st.get("error"):
                break
            time.sleep(0.5)
        return {"ok": True, "claude": not remove, "mode": mode}

    def open_path(self, body: dict) -> dict:
        p = Path(str(body.get("path", ""))).expanduser()
        try:
            p = p.resolve(strict=True)
        except OSError:
            return {"error": "not found", "_status": 404}
        allowed = str(p) in self.created
        if not allowed:
            with self.lock:
                allowed = self.archive.db.execute("SELECT 1 FROM docs WHERE path = ?", (str(p),)).fetchone() is not None
        if not allowed:  # only documents the archive or the assistant know about
            return {"error": "not allowed", "_status": 403}
        target = p.parent if body.get("folder") else p
        self.opener(target)
        return {"opened": str(target)}

    @staticmethod
    def _xdg_open(path: Path) -> None:
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_claude_key(key: str) -> str | None:
    """None when the key works; otherwise a short reason the page can show."""
    try:
        import anthropic
    except ImportError:
        return "sdk_missing"
    try:
        anthropic.Anthropic(api_key=key, max_retries=1, timeout=20).models.list(limit=1)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return "invalid_key"
    except anthropic.APIConnectionError:
        return "no_internet"
    except anthropic.APIStatusError as e:
        return f"Claude API {e.status_code}"
    return None


CLOUD_SETUP = "/usr/libexec/nour/nour-cloud-setup"


def run_cloud_setup(request: dict) -> dict:
    """Runs the root helper through pkexec (polkit decides whether a password is needed)."""
    if not shutil.which("pkexec") or not Path(CLOUD_SETUP).exists():
        return {"error": "not_supported"}
    try:
        p = subprocess.run(["pkexec", CLOUD_SETUP], input=json.dumps(request), capture_output=True,
                           text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    if p.returncode in (126, 127):
        return {"error": "not_authorized"}
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (p.stderr or "failed").strip()[:200]}


ROUTES = {
    ("GET", "/api/status"): lambda hub, body: hub.status(),
    ("GET", "/api/archive/recent"): lambda hub, body: hub.recent(),
    ("GET", "/api/profile"): lambda hub, body: {"profile": hub.profile()},
    ("POST", "/api/chat"): Hub.chat,
    ("POST", "/api/archive/search"): Hub.search,
    ("POST", "/api/archive/ask"): Hub.archive_ask,
    ("POST", "/api/archive/scan"): lambda hub, body: hub.scan(),
    ("POST", "/api/office"): Hub.office,
    ("POST", "/api/profile"): Hub.save_profile,
    ("POST", "/api/language"): Hub.set_language,
    ("POST", "/api/updates/check"): lambda hub, body: hub.check_updates(),
    ("POST", "/api/updates/install"): lambda hub, body: hub.install_updates(),
    ("POST", "/api/open"): Hub.open_path,
    ("POST", "/api/cloud/setup"): Hub.cloud_setup,
}


def _mail(call):
    from ..mail.service import guarded
    return guarded(call)


ROUTES.update({
    ("GET", "/api/mail/status"): lambda hub, body: hub.mail.status(),
    ("POST", "/api/mail/suggest"): lambda hub, body: hub.mail.suggest(body),
    ("POST", "/api/mail/setup"): lambda hub, body: hub.mail.setup(body),
    ("POST", "/api/mail/signout"): lambda hub, body: hub.mail.sign_out(),
    ("POST", "/api/mail/sync"): _mail(lambda m, body: m.sync(str(body.get("folder") or "INBOX"))),
    ("POST", "/api/mail/triage"): _mail(lambda m, body: m.triage()),
    ("POST", "/api/mail/list"): _mail(lambda m, body: m.list(body)),
    ("POST", "/api/mail/message"): _mail(lambda m, body: m.message(body)),
    ("POST", "/api/mail/send"): _mail(lambda m, body: m.send(body)),
    ("POST", "/api/mail/assist"): _mail(lambda m, body: m.assist(body)),
    ("GET", "/api/meet/status"): lambda hub, body: hub.meet.status(),
    ("POST", "/api/meet/new"): lambda hub, body: hub.meet.new(body),
    ("POST", "/api/meet/join"): lambda hub, body: hub.meet.join(body),
    ("POST", "/api/meet/invite"): lambda hub, body: hub.meet.invite_draft(body),
    ("POST", "/api/meet/record/start"): lambda hub, body: hub.meet.record_start(body),
    ("POST", "/api/meet/record/stop"): lambda hub, body: hub.meet.record_stop(body),
})


STREAMS = {
    "/api/chat/stream": Hub.chat_stream,
}


def make_server(hub: Hub, token: str | None = None, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    token = token or secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: dict):
            self._send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost")

        def _authed(self) -> bool:
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE and hmac.compare_digest(v, token):
                    return True
            return False

        def _handle(self, method: str):
            if not self._host_ok():
                return self._json(403, {"error": "bad host"})
            url = urlparse(self.path)
            if method == "GET" and url.path == "/":
                given = parse_qs(url.query).get("t", [""])[0]
                if given and hmac.compare_digest(given, token):
                    # Swap the secret from the URL into a cookie, then drop it from the address.
                    return self._send(303, b"", "text/plain", {
                        "Location": "/", "Set-Cookie": f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/"})
                if not self._authed():
                    return self._send(401, "افتح نور من قائمة التطبيقات.".encode(), "text/plain; charset=utf-8")
                return self._static("index.html")
            if not self._authed():
                return self._json(401, {"error": "unauthorized"})
            if method == "GET" and url.path.startswith("/static/"):
                return self._static(url.path[len("/static/"):])
            if method == "POST" and url.path in STREAMS:
                body = self._read_json()
                if body is None:
                    return
                return self._stream_out(STREAMS[url.path](hub, body))
            route = ROUTES.get((method, url.path))
            if not route:
                return self._json(404, {"error": "not found"})
            body = {}
            if method == "POST":
                body = self._read_json()
                if body is None:
                    return
            try:
                res = route(hub, body)
            except Exception as e:
                log.exception("API error on %s", url.path)
                return self._json(500, {"error": str(e)})
            self._json(res.pop("_status", 200) if isinstance(res, dict) else 200, res)

        def _read_json(self):
            """The request's JSON body, or None after answering with an error."""
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self._json(415, {"error": "JSON required"})  # also blocks simple cross-site form posts
                return None
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "too large"})
                return None
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._json(400, {"error": "invalid JSON"})
                return None
            if not isinstance(body, dict):
                self._json(400, {"error": "JSON object required"})
                return None
            return body

        def _stream_out(self, events):
            """Send events as JSON lines while they are produced. Closing the window or pressing
            Stop drops the connection: the write fails and the generator is closed, which cancels
            the work upstream."""
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                for ev in events:
                    self.wfile.write(json.dumps(ev, ensure_ascii=False).encode() + b"\n")
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                events.close()
            self.close_connection = True

        def _static(self, name: str):
            p = (STATIC / name).resolve()
            if not p.is_relative_to(STATIC.resolve()) or not p.is_file():
                return self._json(404, {"error": "not found"})
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, p.read_bytes(), ctype)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, token
