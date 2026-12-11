"""From a transcript to meeting minutes: summary, decisions and tasks, saved as a document.
Long meetings are summarized in parts first, so they fit the local model's context."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..office import spec as specmod
from ..office.odf import write_odt
from ..providers.base import ProviderError
from ..router import Router

CHUNK = 6000

LABELS = {
    "ar": {"title": "محضر اجتماع", "summary": "الملخص", "decisions": "القرارات", "actions": "المهام",
           "cols": ["المهمة", "المسؤول", "الموعد"], "transcript": "النص الكامل", "none": "لا يوجد",
           "when": "التاريخ والمدة", "minutes": "دقيقة"},
    "en": {"title": "Meeting minutes", "summary": "Summary", "decisions": "Decisions", "actions": "Action items",
           "cols": ["Task", "Owner", "Due"], "transcript": "Full transcript", "none": "None",
           "when": "Date and length", "minutes": "min"},
}

PROMPT = """You write meeting minutes. From the meeting transcript (or notes) below, answer with JSON only:
{{"summary": ["3-6 short points"], "decisions": ["..."], "actions": [{{"task": "...", "owner": "name or empty", "due": "date or empty"}}]}}
Write in {language}. Only what was actually said; no invented names or dates.

Meeting: {title}

{text}"""

NOTES = """Write short notes (bullet points) of this part of a meeting: topics, decisions, tasks with owners and dates.
Write in {language}. Only what was said.

{text}"""


def _chunks(text: str, size: int = CHUNK) -> list[str]:
    parts, cur = [], ""
    for line in text.splitlines():
        if len(cur) + len(line) > size and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    return parts


def summarize(transcript: str, title: str, router: Router, language: str = "ar", private: bool = True,
              provider: str | None = None) -> dict:
    lang_name = "Arabic" if language == "ar" else "English"
    text = transcript
    if len(text) > CHUNK:
        notes = []
        for part in _chunks(text):
            notes.append(router.ask([{"role": "user", "content": NOTES.format(language=lang_name, text=part)}],
                                    private=private, prefer=provider).text)
        text = "\n".join(notes)
    ans = router.ask([{"role": "user", "content": PROMPT.format(language=lang_name, title=title, text=text)}],
                     private=private, prefer=provider)
    m = re.search(r"\{.*\}", ans.text, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    if not data:
        data = {"summary": [ans.text.strip()], "decisions": [], "actions": []}
    clean = lambda xs: [str(x).strip() for x in xs if str(x).strip()] if isinstance(xs, list) else []
    actions = [{k: str(a.get(k, "")).strip() for k in ("task", "owner", "due")}
               for a in data.get("actions", []) if isinstance(a, dict) and str(a.get("task", "")).strip()]
    return {"summary": clean(data.get("summary")), "decisions": clean(data.get("decisions")),
            "actions": actions, "provider": ans.provider}


def document(title: str, notes: dict, transcript: str, language: str, started: float, seconds: float) -> dict:
    L = LABELS[language]
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(started))
    blocks = [{"type": "paragraph", "text": f"{L['when']}: {when} · {max(1, round(seconds / 60))} {L['minutes']}"},
              {"type": "heading", "text": L["summary"]},
              {"type": "bullets", "items": notes["summary"] or [L["none"]]},
              {"type": "heading", "text": L["decisions"]},
              {"type": "bullets", "items": notes["decisions"] or [L["none"]]},
              {"type": "heading", "text": L["actions"]}]
    if notes["actions"]:
        blocks.append({"type": "table", "columns": L["cols"],
                       "rows": [[a["task"], a["owner"], a["due"]] for a in notes["actions"]]})
    else:
        blocks.append({"type": "paragraph", "text": L["none"]})
    if transcript.strip():
        blocks.append({"type": "heading", "text": L["transcript"]})
        blocks += [{"type": "paragraph", "text": p} for p in _chunks(transcript, 1500)]
    full = f"{L['title']}: {title}" if title else L["title"]
    return specmod.validate({"kind": "report", "language": language, "title": full,
                             "filename": f"{full} {time.strftime('%Y-%m-%d %H%M', time.localtime(started))}",
                             "blocks": blocks})


def as_text(title: str, notes: dict, language: str) -> str:
    """The minutes as plain text, for an email to the participants."""
    L = LABELS[language]
    lines = [f"{L['title']}: {title}", "", L["summary"] + ":"] + [f"• {x}" for x in notes["summary"] or [L["none"]]]
    lines += ["", L["decisions"] + ":"] + [f"• {x}" for x in notes["decisions"] or [L["none"]]]
    lines += ["", L["actions"] + ":"]
    for a in notes["actions"] or []:
        extra = " — ".join(x for x in (a["owner"], a["due"]) if x)
        lines.append(f"• {a['task']}" + (f" ({extra})" if extra else ""))
    if not notes["actions"]:
        lines.append(f"• {L['none']}")
    return "\n".join(lines)


def save(spec: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{spec['filename']}.odt"
    i = 2
    while path.exists():
        path = folder / f"{spec['filename']} ({i}).odt"
        i += 1
    return write_odt(spec, path, time.strftime("%Y-%m-%d"))


__all__ = ["summarize", "document", "as_text", "save", "ProviderError"]
