#!/usr/bin/env python3
"""Transcribes a recording with Nour's own speech code (nour_ai.meet.speech), the same engine and model
Nour uses for meeting notes, and prints the speed and the text."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ai-core"))
from nour_ai.meet import speech  # noqa: E402

model = sys.argv[2] if len(sys.argv) > 2 else "small"
t0 = time.monotonic()
r = speech.transcribe(Path(sys.argv[1]), model=model, models_dir="/nonexistent")
took = time.monotonic() - t0
print(f"\n**{model}** — {r['duration']}s of audio, transcribed in {r['seconds']}s "
      f"(real-time factor {r['seconds'] / max(r['duration'], 0.1):.2f}; with model load {took:.1f}s), "
      f"language {r['language']}\n\n> {r['text']}\n")
