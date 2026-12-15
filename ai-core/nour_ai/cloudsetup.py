"""Turns Claude on or off for the whole machine, from Nour's Settings.

The Hub (running as the user) checks the key with Anthropic, then runs
`pkexec /usr/libexec/nour/nour-cloud-setup` with a small JSON request on standard input:

    {"key": "sk-ant-...", "mode": "prefer_cloud"}   # save the key and choose how requests go
    {"key": "", "mode": "prefer_local"}             # remove the key

This program runs as root (polkit: org.nour.cloud-setup). It writes the key to
/etc/nour/secrets.env (root only, 0600), the routing mode to /etc/nour/ai.toml, and restarts
the nour-ai service so the change takes effect at once. The key never goes anywhere else.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .config import MODES

SECRETS = Path("/etc/nour/secrets.env")
SYSTEM_CONFIG = Path("/etc/nour/ai.toml")
KEY_VAR = "ANTHROPIC_API_KEY"
KEY_RE = re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,300}$")


def valid_key(key: str) -> bool:
    return bool(KEY_RE.match(key))


def _write_atomic(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def set_secret(path: Path, var: str, value: str) -> None:
    """Set (or with an empty value, remove) one VAR=value line, keeping the others."""
    lines = path.read_text().splitlines() if path.is_file() else []
    lines = [ln for ln in lines if not re.match(rf"^\s*(export\s+)?{re.escape(var)}\s*=", ln)]
    if value:
        lines.append(f"{var}={value}")
    _write_atomic(path, "\n".join(lines) + ("\n" if lines else ""), 0o600)


def set_mode(path: Path, mode: str) -> None:
    """Set `mode` in the [ai] section of ai.toml, keeping comments and everything else."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    text = path.read_text() if path.is_file() else ""
    out, section, done = [], None, False
    for line in text.splitlines():
        head = re.match(r"^\s*\[\[?([^\]]+)\]\]?\s*$", line)
        if head:
            if section == "ai" and not done:
                out.append(f'mode = "{mode}"')
                done = True
            section = head.group(1).strip()
        elif section == "ai" and re.match(r"^\s*mode\s*=", line):
            line, done = f'mode = "{mode}"', True
        out.append(line)
    if section == "ai" and not done:
        out.append(f'mode = "{mode}"')
        done = True
    if not done:
        out = [f'[ai]\nmode = "{mode}"\n'] + out
    _write_atomic(path, "\n".join(out) + "\n", 0o644)


def apply(request: dict, secrets: Path = SECRETS, cfg_path: Path = SYSTEM_CONFIG) -> dict:
    key = str(request.get("key", "")).strip()
    if key and not valid_key(key):
        raise ValueError("invalid_key_format")
    mode = request.get("mode")
    set_secret(secrets, KEY_VAR, key)
    if mode:
        set_mode(cfg_path, str(mode))
    return {"ok": True, "claude": bool(key), "mode": mode}


def main() -> None:
    if os.geteuid() != 0:
        print(json.dumps({"error": "must run as root (through pkexec)"}))
        sys.exit(1)
    try:
        request = json.loads(sys.stdin.read(4096) or "{}")
        result = apply(request)
    except (ValueError, OSError) as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)
    # The service reads the key when it starts.
    subprocess.run(["systemctl", "restart", "nour-ai.service"], check=False, timeout=60)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
