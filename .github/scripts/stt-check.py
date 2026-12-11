#!/usr/bin/env python3
"""Transcribes a recording with the same engine and model Nour uses for meeting notes."""
import sys, time
from faster_whisper import WhisperModel

t0 = time.monotonic()
model = WhisperModel("small", device="cpu", compute_type="int8")
load = time.monotonic() - t0
t0 = time.monotonic()
segments, info = model.transcribe(sys.argv[1], vad_filter=True, beam_size=1)
text = " ".join(s.text.strip() for s in segments)
took = time.monotonic() - t0
print(f"\nspeech-to-text: model load {load:.1f}s, {info.duration:.1f}s of audio in {took:.1f}s "
      f"(real-time factor {took / info.duration:.2f}), language {info.language}\n\n> {text}\n")
