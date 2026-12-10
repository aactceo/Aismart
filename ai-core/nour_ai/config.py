"""Configuration: /etc/nour/ai.toml, overridden by ~/.config/nour/ai.toml."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

SYSTEM_CONFIG = Path("/etc/nour/ai.toml")
USER_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "nour" / "ai.toml"

# How requests are routed:
#   offline_only  - never leave the machine (government / sensitive use)
#   prefer_local  - local model first, cloud only if the user asks for it or local fails
#   prefer_cloud  - cloud when online, local model when offline
MODES = ("offline_only", "prefer_local", "prefer_cloud")


@dataclass
class CloudProvider:
    name: str
    kind: str                      # "claude" or "openai_compatible"
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    enabled: bool = True


@dataclass
class Config:
    mode: str = "prefer_local"
    local_url: str = "http://127.0.0.1:11434"
    local_model: str = "qwen2.5:3b"
    cloud: list[CloudProvider] = field(default_factory=list)
    connectivity_hosts: list[str] = field(default_factory=lambda: ["1.1.1.1:443", "8.8.8.8:443"])
    check_interval: int = 30
    update_manifest_url: str = "https://updates.nour-os.example/stable/manifest.json"
    auto_download_updates: bool = True
    api_listen: str = "127.0.0.1:8765"


def _merge(cfg: Config, data: dict) -> Config:
    ai = data.get("ai", {})
    if "mode" in ai:
        if ai["mode"] not in MODES:
            raise ValueError(f"unknown mode {ai['mode']!r}; expected one of {MODES}")
        cfg.mode = ai["mode"]
    local = data.get("local", {})
    cfg.local_url = local.get("url", cfg.local_url)
    cfg.local_model = local.get("model", cfg.local_model)
    if "cloud" in data:
        cfg.cloud = [CloudProvider(**p) for p in data["cloud"]]
    net = data.get("network", {})
    cfg.connectivity_hosts = net.get("check_hosts", cfg.connectivity_hosts)
    cfg.check_interval = int(net.get("check_interval", cfg.check_interval))
    upd = data.get("updates", {})
    cfg.update_manifest_url = upd.get("manifest_url", cfg.update_manifest_url)
    cfg.auto_download_updates = bool(upd.get("auto_download", cfg.auto_download_updates))
    cfg.api_listen = data.get("api", {}).get("listen", cfg.api_listen)
    return cfg


def load(paths: list[Path] | None = None) -> Config:
    cfg = Config()
    for path in paths if paths is not None else [SYSTEM_CONFIG, USER_CONFIG]:
        if path.is_file():
            with path.open("rb") as fh:
                cfg = _merge(cfg, tomllib.load(fh))
    return cfg
