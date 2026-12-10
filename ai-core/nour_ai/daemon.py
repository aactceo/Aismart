"""nour-aid: the system AI service. Serves a local-only HTTP API and watches the network."""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, config, connectivity, providers
from .providers.base import ProviderError
from .router import Router
from .updates import UpdateManager

log = logging.getLogger("nour-aid")


class Service:
    def __init__(self, cfg: config.Config, updates: UpdateManager | None = None):
        self.cfg = cfg
        self.local = providers.LocalProvider(cfg.local_url, cfg.local_model)
        self.cloud = []
        for spec in cfg.cloud:
            if not spec.enabled:
                continue
            try:
                self.cloud.append(providers.build(spec))
            except Exception as e:  # e.g. SDK missing: keep running without that provider
                log.warning("cloud provider %s disabled: %s", spec.name, e)
        self.monitor = connectivity.ConnectivityMonitor(
            lambda: connectivity.is_online(cfg.connectivity_hosts), on_online=self._went_online)
        self.router = Router(cfg.mode, self.local, self.cloud, lambda: bool(self.monitor.online))
        self.updates = updates or UpdateManager(cfg.update_manifest_url)
        self._stop = threading.Event()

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
            "cloud": [{"name": p.name, "ready": p.available()} for p in self.cloud],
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
                try:
                    ans = service.router.ask(messages, private=bool(body.get("private")), prefer=body.get("provider"))
                except ProviderError as e:
                    return self._send(503, {"error": str(e)})
                return self._send(200, {"text": ans.text, "provider": ans.provider, "local": ans.local})
            if self.path == "/updates/check":
                st = service.check_updates()
                return self._send(200, {**asdict(st), "has_updates": st.has_updates})
            self._send(404, {"error": "not found"})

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
    server = serve(service)
    log.info("listening on %s (mode=%s)", service.cfg.api_listen, service.cfg.mode)
    server.serve_forever()


if __name__ == "__main__":
    main()
