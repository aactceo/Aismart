"""nour: command line for the Nour AI service."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import config


def _api(path: str, body: dict | None = None, timeout: float = 600) -> dict:
    base = "http://" + config.load().api_listen
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}") | {"_status": e.code}
    except urllib.error.URLError:
        sys.exit("خدمة الذكاء (nour-aid) لا تعمل. شغّلها بـ: systemctl start nour-ai")


def _notify(title: str, body: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "Nour", "-i", "system-software-update", title, body], check=False)
    else:
        print(f"{title}: {body}")


def cmd_ask(a):
    res = _api("/ask", {"prompt": " ".join(a.prompt), "private": a.private, "provider": a.provider})
    if "error" in res:
        sys.exit(res["error"])
    print(res["text"])
    if a.verbose:
        print(f"\n[{res['provider']}]", file=sys.stderr)


def cmd_status(_):
    print(json.dumps(_api("/status"), ensure_ascii=False, indent=2))


def cmd_updates(a):
    if a.action == "install":
        if os.geteuid() != 0:
            sys.exit("التثبيت يحتاج صلاحيات المدير: sudo nour updates install")
        from .updates import UpdateManager
        sys.exit(UpdateManager(config.load().update_manifest_url).install())
    st = _api("/updates/check" if a.action == "check" else "/updates", {} if a.action == "check" else None)
    print(json.dumps(st, ensure_ascii=False, indent=2))


def cmd_notify_watch(a):
    """Runs in the user's desktop session and shows a notification when updates are ready."""
    seen = None
    while True:
        try:
            st = _api("/updates", timeout=5)
        except SystemExit:
            st = {}
        key = (st.get("nour_available"), st.get("system_packages"))
        if st.get("has_updates") and key != seen:
            parts = []
            if st.get("nour_available"):
                parts.append(f"إصدار نور الجديد {st['nour_available']}")
            if st.get("system_packages"):
                parts.append(f"{st['system_packages']} تحديث للنظام")
            ready = "تم تنزيلها وهي جاهزة للتثبيت" if st.get("downloaded") else "جارٍ التنزيل"
            _notify("تحديثات متوفرة", "، ".join(parts) + f" — {ready}")
            seen = key
        if a.once:
            return
        time.sleep(a.interval)


def main(argv=None):
    p = argparse.ArgumentParser(prog="nour", description="Nour OS assistant")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ask", help="ask the assistant")
    s.add_argument("prompt", nargs="+")
    s.add_argument("--private", action="store_true", help="keep this request on this machine")
    s.add_argument("--provider", help="preferred cloud provider name, e.g. claude")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_ask)
    sub.add_parser("status").set_defaults(func=cmd_status)
    s = sub.add_parser("updates")
    s.add_argument("action", nargs="?", default="show", choices=["show", "check", "install"])
    s.set_defaults(func=cmd_updates)
    s = sub.add_parser("notify-watch")
    s.add_argument("--interval", type=int, default=60)
    s.add_argument("--once", action="store_true")
    s.set_defaults(func=cmd_notify_watch)
    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
