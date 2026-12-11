"""Speech to text on this machine with faster-whisper (CTranslate2, int8 on the CPU).
Audio is decoded here (WAV through the standard library, other formats through ffmpeg), so the
transcription does not depend on the PyAV version faster-whisper ships with."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

RATE = 16000


class SpeechError(RuntimeError):
    pass


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None and importlib.util.find_spec("numpy") is not None


def model_source(name: str, models_dir: str) -> str:
    """The model bundled with Nour if present, else its name (downloaded on first use when online)."""
    local = Path(models_dir) / name
    return str(local) if (local / "model.bin").is_file() else name


def load_audio(path: Path):
    """16 kHz mono float32 samples."""
    import numpy as np
    try:
        with wave.open(str(path), "rb") as w:
            if w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2:
                return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    except (wave.Error, EOFError):
        pass
    if not shutil.which("ffmpeg"):
        raise SpeechError("ffmpeg is needed to read this recording")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "a.wav"
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE),
                            "-sample_fmt", "s16", str(out)], capture_output=True, timeout=600)
        if r.returncode != 0:
            raise SpeechError(r.stderr.decode(errors="replace")[-300:])
        return load_audio(out)


_models: dict = {}


def transcribe(path: Path, model: str = "small", models_dir: str = "/usr/share/nour/speech",
               language: str | None = None, expected: tuple[str, ...] = ("ar", "en"), fallback: str = "ar") -> dict:
    """{"text", "segments": [{"start", "end", "text"}], "language", "duration", "seconds"}"""
    if not available():
        raise SpeechError("speech-to-text is not installed (faster-whisper)")
    from faster_whisper import WhisperModel
    src = model_source(model, models_dir)
    if src not in _models:
        _models.clear()  # one model in memory at a time
        _models[src] = WhisperModel(src, device="cpu", compute_type="int8")
    audio = load_audio(path)
    t0 = time.monotonic()
    segments, info = _models[src].transcribe(audio, language=language, vad_filter=True, beam_size=1)
    if language is None and info.language not in expected:
        # Office meetings are in Arabic or English: a guess outside them (noise, accents) is retried
        # in the user's language instead of producing text in the wrong language.
        segments, info = _models[src].transcribe(audio, language=fallback, vad_filter=True, beam_size=1)
    segs = [{"start": round(s.start, 1), "end": round(s.end, 1), "text": s.text.strip()} for s in segments]
    return {"text": "\n".join(s["text"] for s in segs if s["text"]), "segments": segs, "language": info.language,
            "duration": round(info.duration, 1), "seconds": round(time.monotonic() - t0, 1)}
