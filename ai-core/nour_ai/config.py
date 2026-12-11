"""Configuration: /etc/nour/ai.toml, overridden by ~/.config/nour/ai.toml.

On a managed (enterprise) machine /etc/nour/policy.toml is applied last: what it sets cannot be
changed by users. It uses the same sections as ai.toml plus [organization] and [policy]; see
enterprise.py for how it arrives (signed by the organization, pulled by nour-enterprise)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

SYSTEM_CONFIG = Path("/etc/nour/ai.toml")
POLICY = Path("/etc/nour/policy.toml")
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
    local_model: str = "qwen3:1.7b"
    cloud: list[CloudProvider] = field(default_factory=list)
    connectivity_hosts: list[str] = field(default_factory=lambda: ["1.1.1.1:443", "8.8.8.8:443"])
    check_interval: int = 30
    update_manifest_url: str = "https://github.com/aactceo/Aismart/releases/latest/download/manifest.json"
    auto_download_updates: bool = True
    update_keys_dir: str = "/etc/nour/keys"
    api_listen: str = "127.0.0.1:8765"
    archive_folders: list[str] = field(default_factory=lambda: ["~/Documents", "~/Desktop", "~/Downloads",
                                                                "~/المستندات", "~/سطح المكتب", "~/التنزيلات"])
    archive_db: str = "~/.local/share/nour/archive.db"
    embed_model: str = "bge-m3"
    auto_classify: bool = True
    classify_per_scan: int = 10
    min_similarity: float = 0.45
    # Nour Mail: an organization can preset its own mail server ([mail] imap_host, smtp_host, ...).
    mail: dict = field(default_factory=dict)
    # Nour Meet: the video meeting server (an organization can run its own Jitsi Meet) and speech model.
    meet_server: str = "https://meet.jit.si"
    speech_model: str = "small"
    speech_dir: str = "/usr/share/nour/speech"
    # Set only by an organization policy:
    organization: dict = field(default_factory=dict)  # {"name": ..., "support": ...}
    force_private: bool = False                       # every request stays on the machine
    audit: bool = False                               # log cloud use (no content) on the machine
    locked: list[str] = field(default_factory=list)   # sections the policy fixed, for the UI

    @property
    def managed(self) -> bool:
        return bool(self.organization)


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
    cfg.update_keys_dir = upd.get("keys_dir", cfg.update_keys_dir)
    cfg.api_listen = data.get("api", {}).get("listen", cfg.api_listen)
    arc = data.get("archive", {})
    cfg.archive_folders = arc.get("folders", cfg.archive_folders)
    cfg.archive_db = arc.get("db", cfg.archive_db)
    cfg.embed_model = arc.get("embed_model", cfg.embed_model)
    cfg.auto_classify = bool(arc.get("auto_classify", cfg.auto_classify))
    cfg.classify_per_scan = int(arc.get("classify_per_scan", cfg.classify_per_scan))
    cfg.min_similarity = float(arc.get("min_similarity", cfg.min_similarity))
    mail = data.get("mail", {})
    if mail:
        cfg.mail = cfg.mail | {k: mail[k] for k in ("imap_host", "imap_port", "smtp_host", "smtp_port",
                                                     "smtp_security", "domain") if k in mail}
    meet = data.get("meet", {})
    cfg.meet_server = str(meet.get("server", cfg.meet_server)).rstrip("/")
    cfg.speech_model = meet.get("speech_model", cfg.speech_model)
    cfg.speech_dir = meet.get("speech_dir", cfg.speech_dir)
    return cfg


POLICY_SECTIONS = {"organization", "policy", "ai", "local", "cloud", "network", "updates", "archive", "mail", "meet"}


def apply_policy(cfg: Config, policy: dict) -> Config:
    """Apply an organization policy on top of everything else."""
    unknown = set(policy) - POLICY_SECTIONS
    if unknown:
        raise ValueError(f"unknown policy sections: {sorted(unknown)}")
    cfg = _merge(cfg, {k: v for k, v in policy.items() if k not in ("organization", "policy")})
    org = policy.get("organization", {})
    cfg.organization = {"name": str(org.get("name", "")) or "?", "support": str(org.get("support", ""))}
    rules = policy.get("policy", {})
    cfg.force_private = bool(rules.get("force_private", False))
    cfg.audit = bool(rules.get("audit", False))
    if "allowed_cloud" in rules:  # also removes providers a user added in their own ai.toml
        allowed = set(rules["allowed_cloud"])
        cfg.cloud = [c for c in cfg.cloud if c.name in allowed]
    if cfg.force_private or cfg.mode == "offline_only":
        cfg.cloud = []
    cfg.locked = sorted(k for k in policy if k not in ("organization",)) + (["private"] if cfg.force_private else [])
    return cfg


def load(paths: list[Path] | None = None, policy_path: Path | None = POLICY) -> Config:
    cfg = Config()
    for path in paths if paths is not None else [SYSTEM_CONFIG, USER_CONFIG]:
        if path.is_file():
            with path.open("rb") as fh:
                cfg = _merge(cfg, tomllib.load(fh))
    if policy_path is not None and policy_path.is_file():
        with policy_path.open("rb") as fh:
            cfg = apply_policy(cfg, tomllib.load(fh))
    return cfg
