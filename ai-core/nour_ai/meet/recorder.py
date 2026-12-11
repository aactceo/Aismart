"""Records a meeting: the microphone and what the speakers play (the other participants), mixed into
one 16 kHz mono WAV, through PipeWire's PulseAudio interface and ffmpeg."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path


class RecorderError(RuntimeError):
    pass


class Recorder:
    def __init__(self, command=None):
        self.proc: subprocess.Popen | None = None
        self.path: Path | None = None
        self.started = 0.0
        self.command = command or self._command

    @staticmethod
    def _command(out: Path) -> list[str]:
        if not shutil.which("ffmpeg"):
            raise RecorderError("ffmpeg is not installed")
        return ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                "-f", "pulse", "-i", "default",                 # microphone
                "-f", "pulse", "-i", "@DEFAULT_MONITOR@",       # the meeting's sound from the speakers
                "-filter_complex", "amix=inputs=2:duration=longest:normalize=0",
                "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(out)]

    @property
    def active(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, out: Path) -> None:
        if self.active:
            raise RecorderError("already recording")
        out.parent.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(self.command(out), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE)
        time.sleep(0.3)
        if self.proc.poll() is not None:
            err = self.proc.stderr.read().decode(errors="replace")[-300:] if self.proc.stderr else ""
            self.proc = None
            raise RecorderError(f"recording did not start: {err}")
        self.path, self.started = out, time.time()

    def stop(self) -> Path:
        if not self.proc:
            raise RecorderError("not recording")
        proc, self.proc = self.proc, None
        try:
            proc.communicate(b"q", timeout=10)  # ffmpeg finishes the file cleanly on "q"
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(5)
        except (BrokenPipeError, ValueError):
            proc.wait(5)
        return self.path

    def elapsed(self) -> int:
        return int(time.time() - self.started) if self.active else 0
