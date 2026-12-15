#!/usr/bin/env python3
"""Asks the local model the questions users actually ask, through Nour's own router (system prompt,
echo check and retry), and writes the answers so they can be read. Fails if an answer is empty or
only repeats the question."""
import re, sys, time

from nour_ai.providers import LocalProvider
from nour_ai.router import Router, is_echo

# question -> words the answer must contain (any one of them)
QUESTIONS = {"من طورك ؟": ["الطراونة"], "من أنت؟": ["نور"], "ما هو نظام نور؟": ["نور"], "مرحبا": [],
             "اكتب جملة ترحيب قصيرة لموظف جديد.": [], "Who developed you?": ["Tarawneh"],
             "What can you help me with?": []}
ARABIC = re.compile("[\u0600-\u06FF]")
LATIN = re.compile("[A-Za-z]")


def main(model):
    local = LocalProvider("http://127.0.0.1:11434", model)
    local.warm()
    router = Router("prefer_local", local, [], lambda: False)
    rows, bad = [], 0
    for q, must in QUESTIONS.items():
        t0 = time.monotonic(); first = None; text = ""; notes = []
        try:
            for ev in router.ask_stream([{"role": "user", "content": q}]):
                if "switch" in ev:
                    notes.append(ev["switch"])
                if ev.get("text"):
                    first = first or time.monotonic() - t0
                    text += ev["text"]
        except Exception as e:  # noqa: BLE001
            notes.append(f"error: {e}")
        ok = bool(text.strip()) and not is_echo(text, q)
        if must and not any(m in text for m in must):
            ok = False; notes.append("missing " + "/".join(must))
        letters = ARABIC if ARABIC.search(q) else LATIN
        other = LATIN if letters is ARABIC else ARABIC
        if len(other.findall(text)) > len(letters.findall(text)):
            ok = False; notes.append("wrong language")
        bad += not ok
        rows.append(f"### {q}\n\n{'OK' if ok else 'FAIL'} — first word {first or 0:.1f}s, total {time.monotonic() - t0:.1f}s"
                    f"{' — ' + ', '.join(notes) if notes else ''}\n\n> " + text.strip().replace("\n", "\n> ") + "\n")
        print(rows[-1], flush=True)
    with open("chat-check.md", "w") as fh:
        fh.write(f"## Chat check: {model}\n\n" + "\n".join(rows))
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1] if len(sys.argv) > 1 else "qwen3:1.7b") else 0)
