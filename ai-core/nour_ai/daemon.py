"""nour-aid: the system AI service. Serves a local-only HTTP API and watches the network."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, config, connectivity
from .providers.base import ProviderError
from .router import Router
from .runtime import build_providers
from .updates import UpdateManager

log = logging.getLogger("nour-aid")
AUDIT_LOG = Path("/var/log/nour/audit.jsonl")


class Service:
    def __init__(self, cfg: config.Config, updates: UpdateManager | None = None, audit_log: Path = AUDIT_LOG):
        self.cfg = cfg
        self.audit_log = audit_log
        self._audit_lock = threading.Lock()
        self.local, self.cloud = build_providers(cfg)
        self.monitor = connectivity.ConnectivityMonitor(
            lambda: connectivity.is_online(cfg.connectivity_hosts), on_online=self._went_online)
        self.router = Router(cfg.mode, self.local, self.cloud, lambda: bool(self.monitor.online),
                             force_private=cfg.force_private, on_answer=self._audit if cfg.audit else None)
        self.updates = updates or UpdateManager(cfg.update_manifest_url, keys_dir=Path(cfg.update_keys_dir))
        self._stop = threading.Event()
        self.last_request = 0.0  # when someone last asked (the archive waits for quiet moments)
        self.active = 0          # answers being written now
        self._active_lock = threading.Lock()

    def keep_warm(self) -> None:
        """Load the local model at start, and again whenever the runtime has dropped it, so a
        question never waits for the model to be read from disk."""
        while not self._stop.is_set():
            if self.local.available() and not self.local.loaded():
                log.info("loading the local model %s", self.cfg.local_model)
                if self.local.warm():
                    log.info("local model ready")
            self._stop.wait(60)

    def busy(self, delta: int) -> None:
        with self._active_lock:
            self.active += delta
            self.last_request = time.time()

    def _audit(self, answer) -> None:
        """Organization audit: which service answered and when. Never the question or the answer."""
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": answer.provider,
                 "local": answer.local, "answer_chars": len(answer.text)}
        try:
            with self._audit_lock:
                self.audit_log.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.audit_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
                with os.fdopen(fd, "a") as fh:
                    fh.write(json.dumps(entry) + "\n")
        except OSError as e:
            log.warning("audit log not written: %s", e)

    def _went_online(self) -> None:
        log.info("network is up: checking for updates")
        threading.Thread(target=self.check_updates, daemon=True).start()

    def check_updates(self):
        state = self.updates.check(download=self.cfg.auto_download_updates)
        log.info("update check: nour=%s system_packages=%d", state.nour_available, state.system_packages)
        return state

    def watch_network(self) -> None:
        while not self._stop.is_set():
            self.monitor.poll()
            self._stop.wait(self.cfg.check_interval)

    def status(self) -> dict:
        return {
            "version": __version__,
            "mode": self.cfg.mode,
            "online": bool(self.monitor.online),
            "local_model": self.cfg.local_model,
            "local_ready": self.local.available(),
            "local_loaded": self.local.loaded(),
            "busy": self.active > 0,
            "idle_seconds": int(time.time() - self.last_request) if self.last_request else None,
            "cloud": [{"name": p.name, "ready": p.available()} for p in self.cloud],
            "organization": self.cfg.organization or None,
            "force_private": self.cfg.force_private,
            "locked": self.cfg.locked,
        }


def make_handler(service: Service):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):
            if self.path == "/status":
                return self._send(200, service.status())
            if self.path == "/updates":
                st = service.updates.load_state()
                return self._send(200, {**asdict(st), "has_updates": st.has_updates})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            try:
                body = self._body()
            except ValueError:
                return self._send(400, {"error": "invalid JSON"})
            if self.path == "/ask":
                messages = body.get("messages") or [{"role": "user", "content": body.get("prompt", "")}]
                service.busy(+1)
                try:
                    ans = service.router.ask(messages, private=bool(body.get("private")), prefer=body.get("provider"))
                except ProviderError as e:
                    return self._send(503, {"error": str(e)})
                finally:
                    service.busy(-1)
                return self._send(200, {"text": ans.text, "provider": ans.provider, "local": ans.local})
            if self.path == "/ask/stream":
                return self._stream(body)
            if self.path == "/updates/check":
                st = service.check_updates()
                return self._send(200, {**asdict(st), "has_updates": st.has_updates})
            self._send(404, {"error": "not found"})

        def _stream(self, body: dict) -> None:
            """The answer as JSON lines while it is written. If the caller goes away, writing fails,
            the generator is closed, and that drops the model's connection, which stops it."""
            messages = body.get("messages") or [{"role": "user", "content": body.get("prompt", "")}]
            gen = service.router.ask_stream(messages, private=bool(body.get("private")), prefer=body.get("provider"),
                                            system=body.get("system"))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()  # HTTP/1.0: the end of the answer is the end of the connection
            service.busy(+1)
            try:
                for event in gen:
                    self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
                    self.wfile.flush()
                self.wfile.write(b'{"done": true}\n')
            except ProviderError as e:
                try:
                    self.wfile.write(json.dumps({"error": str(e)}, ensure_ascii=False).encode() + b"\n")
                except OSError:
                    pass
            except OSError:
                log.info("answer cancelled by the caller")
            finally:
                gen.close()
                service.busy(-1)

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

    return Handler


def serve(service: Service) -> ThreadingHTTPServer:
    host, _, port = service.cfg.api_listen.rpartition(":")
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("api.listen must be a loopback address")
    return ThreadingHTTPServer((host, int(port)), make_handler(service))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    service = Service(config.load())
    threading.Thread(target=service.watch_network, daemon=True).start()
    threading.Thread(target=service.keep_warm, daemon=True).start()
    server = serve(service)
    log.info("listening on %s (mode=%s)", service.cfg.api_listen, service.cfg.mode)
    server.serve_forever()


if __name__ == "__main__":
    main()
