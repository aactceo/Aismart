"""Nour Meet as the Hub uses it: start or join a meeting, record (with consent), and the minutes job."""
from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from ..office.spec import is_arabic
from ..providers.base import ProviderError
from . import minutes, speech
from .recorder import Recorder, RecorderError

FOLDER = {"ar": "اجتماعات نور", "en": "Nour Meetings"}


def _open_url(url: str) -> None:
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class MeetService:
    def __init__(self, cfg, router, docs_dir=None, recorder: Recorder | None = None, opener=_open_url,
                 transcribe=None, on_saved=lambda p: None, language=lambda: "ar"):
        self.cfg = cfg
        self.router = router
        self.docs_dir = docs_dir            # callable -> Path
        self.recorder = recorder or Recorder()
        self.opener = opener
        self.transcribe = transcribe or (lambda p: speech.transcribe(p, cfg.speech_model, cfg.speech_dir,
                                                                       fallback=self.language()))
        self.on_saved = on_saved
        self.language = language
        self.meeting: dict | None = None
        self.job: dict = {"state": "idle"}
        self.lock = threading.Lock()

    def status(self) -> dict:
        return {"server": self.cfg.meet_server, "meeting": self.meeting, "recording": self.recorder.active,
                "elapsed": self.recorder.elapsed(), "speech": speech.available(), "job": self.job}

    def new(self, body: dict) -> dict:
        title = str(body.get("title", "")).strip()[:120]
        room = "Nour-" + secrets.token_urlsafe(12).replace("_", "").replace("-", "")[:16]
        url = f"{self.cfg.meet_server}/{room}"
        self.meeting = {"title": title, "url": url, "started": time.time()}
        if body.get("open", True):
            self.opener(url)
        return {"meeting": self.meeting}

    def join(self, body: dict) -> dict:
        link = str(body.get("link", "")).strip()
        u = urlparse(link)
        if u.scheme != "https" or not u.netloc or not re.match(r"^[A-Za-z0-9.-]+(:\d+)?$", u.netloc):
            return {"error": "a meeting link starting with https:// is required", "_status": 400}
        self.meeting = {"title": str(body.get("title", "")).strip()[:120], "url": link, "started": time.time()}
        self.opener(link)
        return {"meeting": self.meeting}

    def invite_draft(self, body: dict) -> dict:
        """An invitation email, written by the assistant, for the user to review in Nour Mail."""
        m = self.meeting or {}
        url = str(body.get("url") or m.get("url") or "")
        if not url:
            return {"error": "no meeting", "_status": 400}
        title = str(body.get("title") or m.get("title") or "")
        when = str(body.get("when", "")).strip() or ("الآن" if self.language() == "ar" else "now")
        lang = "Arabic" if self.language() == "ar" or is_arabic(title) else "English"
        prompt = (f"Write a short, polite meeting invitation email in {lang}. Meeting: {title or '-'}. "
                  f"When: {when}. Link (copy exactly, on its own line): {url}. It opens in any browser; no "
                  'account needed. Answer with JSON only: {"subject": "...", "body": "..."}')
        try:
            ans = self.router.ask([{"role": "user", "content": prompt}], private=not body.get("provider"),
                                  prefer=body.get("provider") or None)
        except ProviderError as e:
            return {"error": str(e), "_status": 503}
        mt = re.search(r"\{.*\}", ans.text, re.S)

        try:
            data = json.loads(mt.group(0)) if mt else {}
        except ValueError:
            data = {}
        text = str(data.get("body") or ans.text).strip()
        if url not in text:
            text += f"\n\n{url}"
        return {"subject": str(data.get("subject") or title or "Meeting").strip(), "body": text,
                "provider": ans.provider}

    def record_start(self, body: dict) -> dict:
        if body.get("consent") is not True:
            return {"error": "consent required", "_status": 400}
        if self.job.get("state") == "working":
            return {"error": "busy", "_status": 409}
        out = Path.home() / ".cache" / "nour" / "meet" / f"meeting-{time.strftime('%Y%m%d-%H%M%S')}.wav"
        try:
            self.recorder.start(out)
        except RecorderError as e:
            return {"error": str(e), "_status": 500}
        if not self.meeting:
            self.meeting = {"title": str(body.get("title", "")).strip()[:120], "url": "", "started": time.time()}
        self.meeting["recording_started"] = time.time()
        return self.status()

    def record_stop(self, body: dict) -> dict:
        try:
            path = self.recorder.stop()
        except RecorderError as e:
            return {"error": str(e), "_status": 409}
        m = dict(self.meeting or {})
        self.job = {"state": "working", "step": "transcribing", "path": None}
        threading.Thread(target=self._minutes_job, args=(path, m, bool(body.get("keep_audio")),
                                                         body.get("provider") or None), daemon=True).start()
        return self.status()

    def _minutes_job(self, audio: Path, meeting: dict, keep_audio: bool, provider: str | None) -> None:
        started = meeting.get("recording_started") or time.time()
        try:
            tr = self.transcribe(audio)
            title = meeting.get("title") or ""
            lang = "ar" if tr.get("language") == "ar" or is_arabic(tr.get("text", "")) else "en"
            if not tr.get("text", "").strip():
                raise RuntimeError("no speech was heard in the recording")
            self.job = {"state": "working", "step": "writing"}
            notes = minutes.summarize(tr["text"], title, self.router, lang, private=not provider, provider=provider)
            spec = minutes.document(title, notes, tr["text"], lang, started, tr.get("duration") or 0)
            folder = (self.docs_dir() if self.docs_dir else Path.home()) / FOLDER[lang]
            path = minutes.save(spec, folder)
            self.on_saved(str(path))
            self.job = {"state": "done", "path": str(path), "title": spec["title"],
                        "text": minutes.as_text(title or spec["title"], notes, lang), "notes": notes,
                        "provider": notes.get("provider")}
        except (speech.SpeechError, ProviderError, RuntimeError, OSError, ValueError) as e:
            self.job = {"state": "failed", "error": str(e), "audio": str(audio)}  # kept, to try again
            return
        if not keep_audio:
            audio.unlink(missing_ok=True)
