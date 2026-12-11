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
from pathlib import Path
import urllib.request

from . import config
from .i18n import join, tr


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
        sys.exit(tr("خدمة الذكاء (nour-aid) لا تعمل. شغّلها بـ: systemctl start nour-ai",
                    "The AI service (nour-aid) is not running. Start it with: systemctl start nour-ai"))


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
            sys.exit(tr("التثبيت يحتاج صلاحيات المدير: sudo nour updates install",
                        "Installing needs administrator rights: sudo nour updates install"))
        from .updates import UpdateManager
        cfg = config.load()
        sys.exit(UpdateManager(cfg.update_manifest_url, keys_dir=Path(cfg.update_keys_dir)).install())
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
                parts.append(tr(f"إصدار نور الجديد {st['nour_available']}", f"New Nour release {st['nour_available']}"))
            if st.get("system_packages"):
                parts.append(tr(f"{st['system_packages']} تحديث للنظام", f"{st['system_packages']} system updates"))
            ready = tr("تم تنزيلها وهي جاهزة للتثبيت", "downloaded and ready to install") if st.get("downloaded") \
                else tr("جارٍ التنزيل", "downloading")
            _notify(tr("تحديثات متوفرة", "Updates available"), join(parts) + f" — {ready}")
            seen = key
        if a.once:
            return
        time.sleep(a.interval)


def _assistant_quiet(cfg, quiet_seconds: int = 180) -> bool:
    """True when nobody is using the assistant now or was a moment ago."""
    try:
        with urllib.request.urlopen(f"http://{cfg.api_listen}/status", timeout=3) as r:
            st = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError):
        return True
    idle = st.get("idle_seconds")
    return not st.get("busy") and (idle is None or idle >= quiet_seconds)


def _archive_cmd(a):
    """Archive commands run in-process as the current user: each user's index stays in their home."""
    import logging
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    from pathlib import Path
    from .runtime import build_router, open_archive
    cfg = config.load()
    classify = a.action == "scan" and not getattr(a, "no_classify", False)
    if classify and a.action == "scan" and not _assistant_quiet(cfg):
        # Classifying uses the same local model as the assistant: never make a person wait for it.
        classify = False
    arc = open_archive(cfg, with_classifier=classify)
    try:
        if a.action == "scan":
            folders = [Path(f) for f in (a.folders or cfg.archive_folders)]
            r = arc.scan(folders, classify_limit=cfg.classify_per_scan)
            print(tr(f"جديد: {r.added}  محدَّث: {r.updated}  بلا تغيير: {r.unchanged}  محذوف: {r.removed}  تعذّر: {len(r.failed)}",
                     f"new: {r.added}  updated: {r.updated}  unchanged: {r.unchanged}  removed: {r.removed}  failed: {len(r.failed)}"))
            for f in r.failed:
                print(f"  ✗ {f}")
        elif a.action == "search":
            hits = arc.search(" ".join(a.query), limit=a.limit, category=a.category)
            if not hits:
                print(tr("لا توجد نتائج.", "No results."))
            for i, h in enumerate(hits, 1):
                print(f"{i}. {h.path}" + (f"  [{h.category}]" if h.category else ""))
                if h.summary:
                    print(f"   {h.summary}")
                print("   " + h.snippet.replace("\n", " ")[:200])
        elif a.action == "ask":
            from .archive.ai import answer
            res = answer(" ".join(a.query), arc, build_router(cfg), private=a.provider is None, provider=a.provider)
            print(res["text"])
            if res["sources"]:
                print(tr("\nالمصادر:", "\nSources:"))
                for s in res["sources"]:
                    print(f"  - {s['path']}")
        elif a.action == "stats":
            print(json.dumps(arc.stats(), ensure_ascii=False, indent=2))
    finally:
        arc.close()


def cmd_office(a):
    """Runs in-process as the current user so the file lands in their Documents folder."""
    import logging
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    from pathlib import Path
    from .office import assistant, validate
    from .runtime import build_router
    out_dir = Path(a.out).expanduser() if a.out else None
    try:
        if a.spec:
            doc = validate(json.loads(Path(a.spec).read_text()))
            path = assistant.render(doc, out_dir or assistant.documents_dir(), a.format)
            res = {"path": str(path), "title": doc["title"], "provider": None, "plan": doc}
        else:
            if not a.request:
                sys.exit(tr("اكتب طلبك، مثال: nour office \"اكتب خطاب طلب إجازة\"",
                            "Describe the document, e.g.: nour office \"Write a leave request letter\""))
            res = assistant.create(" ".join(a.request), build_router(config.load()), out_dir, a.format,
                                   private=a.private, provider=a.provider)
    except (assistant.OfficeError, ValueError, OSError) as e:
        sys.exit(tr(f"تعذّر إنشاء المستند: {e}", f"Could not create the document: {e}"))
    print(tr(f"تم إنشاء «{res['title']}»: {res['path']}", f"Created “{res['title']}”: {res['path']}"))
    if a.show_plan:
        print(json.dumps(res["plan"], ensure_ascii=False, indent=2))
    if a.open and shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", res["path"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
    arc = sub.add_parser("archive", help="smart archive").add_subparsers(dest="action", required=True)
    s = arc.add_parser("scan", help="index documents (only new or changed files)")
    s.add_argument("folders", nargs="*")
    s.add_argument("--no-classify", action="store_true")
    s = arc.add_parser("search", help="search by keyword and meaning")
    s.add_argument("query", nargs="+")
    s.add_argument("-n", "--limit", type=int, default=10)
    s.add_argument("-c", "--category")
    s = arc.add_parser("ask", help="ask a question about your documents")
    s.add_argument("query", nargs="+")
    s.add_argument("--provider", help="send excerpts to this cloud provider (default: stay on this machine)")
    arc.add_parser("stats", help="index statistics")
    for p_ in arc.choices.values():
        p_.set_defaults(func=_archive_cmd)
    s = sub.add_parser("office", help="write a letter, memo, report or spreadsheet from a request")
    s.add_argument("request", nargs="*")
    s.add_argument("-f", "--format", default="native", choices=["native", "office", "pdf"],
                   help="native = ODT/ODS, office = DOCX/XLSX, pdf")
    s.add_argument("-o", "--out", help="output folder (default: Documents)")
    s.add_argument("--open", action="store_true", help="open the file when done")
    s.add_argument("--private", action="store_true", help="keep this request on this machine")
    s.add_argument("--provider", help="preferred cloud provider, e.g. claude")
    s.add_argument("--spec", help="build from a saved JSON plan instead of a request")
    s.add_argument("--show-plan", action="store_true")
    s.set_defaults(func=cmd_office)
    s = sub.add_parser("notify-watch")
    s.add_argument("--interval", type=int, default=60)
    s.add_argument("--once", action="store_true")
    s.set_defaults(func=cmd_notify_watch)
    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
