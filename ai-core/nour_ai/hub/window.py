"""nour-hub: opens the Nour Hub in its own window (Qt WebEngine), or in the browser as a fallback."""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser

from .. import config
from ..runtime import build_router, open_archive
from .server import Hub, make_server


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="nour-hub")
    ap.add_argument("--browser", action="store_true", help="open in the web browser instead of a window")
    ap.add_argument("--print-url", action="store_true", help="only print the address (for testing)")
    ap.add_argument("--view", choices=["home", "chat", "mail", "meet", "archive", "office", "settings"],
                    help="open on this page")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(name)s: %(message)s")

    cfg = config.load()
    hub = Hub(cfg, open_archive(cfg, with_classifier=False), build_router(cfg))
    server, token = make_server(hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/?t={token}" + (f"#{a.view}" if a.view and a.view != "home" else "")

    if a.print_url:
        print(url, flush=True)
        threading.Event().wait()
    if not a.browser:
        try:
            from PyQt6.QtCore import Qt, QUrl
            from PyQt6.QtGui import QIcon
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWidgets import QApplication
        except ImportError:
            a.browser = True
    if a.browser:
        webbrowser.open(url)
        print("نور يعمل. اضغط Ctrl+C للإغلاق.")
        threading.Event().wait()
        return

    app = QApplication([sys.argv[0]])  # WebEngine fails to start with an empty argument list
    app.setApplicationName("Nour")
    app.setDesktopFileName("nour-hub")
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    view = QWebEngineView()
    view.setWindowTitle("نور")
    view.setWindowIcon(QIcon.fromTheme({"mail": "nour-mail", "meet": "nour-meet"}.get(a.view, "nour"), QIcon.fromTheme("nour")))
    view.resize(1280, 820)
    view.load(QUrl(url))
    view.show()
    app.exec()
    server.shutdown()


if __name__ == "__main__":
    main()
