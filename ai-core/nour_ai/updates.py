"""Update checks. Runs when the machine comes online: reads the Nour update manifest
and the Debian package lists, downloads what is new, and leaves installing to the user.

Nothing in the Nour manifest is used until its Ed25519 signature checks out against a key in
/etc/nour/keys (see signing.py) and its expiry date has not passed. The expiry stops an
attacker from replaying an old, validly signed manifest to hold machines on a vulnerable
version. Debian packages are verified by apt with Debian's own archive keys."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
import re
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from . import __version__, signing

STATE_FILE = Path("/var/lib/nour/updates.json")
CACHE_DIR = Path("/var/cache/nour/updates")


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split(".") if x.isdigit())


class UntrustedManifest(Exception):
    """Signed by nobody we trust, expired, or malformed: ignore it entirely."""


def parse_manifest(raw: bytes, signature: bytes, keys: list[signing.TrustedKey], now: float) -> dict:
    try:
        signing.verify(raw, signature, keys)
    except signing.SignatureError as e:
        raise UntrustedManifest(str(e)) from e
    try:
        manifest = json.loads(raw)
        version = str(manifest["version"])
        expires = datetime.fromisoformat(str(manifest["expires"]))
    except (ValueError, KeyError, TypeError) as e:
        raise UntrustedManifest(f"malformed manifest: {e}") from e
    if not version_tuple(version):
        raise UntrustedManifest(f"bad version {version!r}")
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires.timestamp() < now:
        raise UntrustedManifest(f"manifest expired on {expires.date()}")
    comps = manifest.get("components", [])
    if not isinstance(comps, list):
        raise UntrustedManifest("components must be a list")
    for c in comps:
        if not (isinstance(c, dict) and isinstance(c.get("name"), str) and isinstance(c.get("url"), str)
                and re.fullmatch(r"[0-9a-f]{64}", str(c.get("sha256", ""))) and component_file(c)):
            raise UntrustedManifest(f"bad component entry {c!r}")
    return manifest


def component_file(comp: dict) -> str:
    """Local file name for a component: the URL's last path segment, nothing else."""
    name = Path(urlparse(comp["url"]).path).name
    return name if re.fullmatch(r"[A-Za-z0-9._+~-]+", name) and not name.startswith(".") else ""


@dataclass
class UpdateState:
    checked_at: float = 0.0
    nour_current: str = __version__
    nour_available: str | None = None
    notes: str | dict = ""  # one text, or {"ar": ..., "en": ...}
    system_packages: int = 0
    downloaded: bool = False
    error: str | None = None
    components: list[dict] = field(default_factory=list)

    @property
    def has_updates(self) -> bool:
        return bool(self.nour_available) or self.system_packages > 0


class UpdateManager:
    def __init__(self, manifest_url: str, state_file: Path = STATE_FILE, cache_dir: Path = CACHE_DIR,
                 current_version: str = __version__, fetch=None, run=subprocess.run,
                 keys: list[signing.TrustedKey] | None = None, keys_dir: Path = signing.KEYS_DIR,
                 now=time.time):
        self.manifest_url = manifest_url
        self.keys = keys if keys is not None else signing.load_trusted_keys(keys_dir)
        self._now = now
        self.state_file = state_file
        self.cache_dir = cache_dir
        self.current_version = current_version
        self._fetch = fetch or self._http_get
        self._run = run

    @staticmethod
    def _http_get(url: str) -> bytes:
        with urllib.request.urlopen(url, timeout=60) as resp:
            return resp.read()

    def load_state(self) -> UpdateState:
        try:
            return UpdateState(**json.loads(self.state_file.read_text()))
        except (OSError, ValueError, TypeError):
            return UpdateState(nour_current=self.current_version)

    def _save(self, state: UpdateState) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=2))

    def _count_apt_upgrades(self) -> int:
        if not shutil.which("apt-get"):
            return 0
        self._run(["apt-get", "update", "-qq"], check=False, capture_output=True)
        out = self._run(["apt-get", "-s", "upgrade"], check=False, capture_output=True, text=True).stdout
        return sum(1 for line in out.splitlines() if line.startswith("Inst "))

    def check(self, download: bool = True) -> UpdateState:
        state = UpdateState(checked_at=time.time(), nour_current=self.current_version)
        try:
            raw = self._fetch(self.manifest_url)
            sig = self._fetch(self.manifest_url + ".sig")
            manifest = parse_manifest(raw, sig, self.keys, self._now())
            if version_tuple(manifest["version"]) > version_tuple(self.current_version):
                state.nour_available = manifest["version"]
                notes = manifest.get("notes", "")
                state.notes = notes if isinstance(notes, (str, dict)) else ""
                state.components = manifest.get("components", [])
        except UntrustedManifest as e:  # possibly an attack: say so, use nothing from it
            state.error = f"untrusted: {e}"
        except Exception as e:  # network or manifest problem: record it, never crash the daemon
            state.error = f"manifest: {e}"
        state.system_packages = self._count_apt_upgrades()
        if download and state.has_updates:
            state.downloaded = self.download(state)
        self._save(state)
        return state

    def download(self, state: UpdateState) -> bool:
        ok = True
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        for comp in state.components:
            target = self.cache_dir / component_file(comp)
            # Relative URLs resolve against the manifest's own location, so an organization can
            # mirror the whole update folder and the signed manifest stays valid.
            data = self._fetch(urljoin(self.manifest_url, comp["url"]))
            if hashlib.sha256(data).hexdigest() != comp["sha256"]:
                state.error = f"checksum mismatch for {comp['name']}; file discarded"
                ok = False
                continue
            target.write_bytes(data)
        if state.system_packages and shutil.which("apt-get"):
            r = self._run(["apt-get", "-y", "-qq", "--download-only", "upgrade"], check=False, capture_output=True)
            ok = ok and r.returncode == 0
        return ok

    def install(self) -> int:
        """Apply downloaded updates. Called only after the user approves."""
        rc = 0
        if shutil.which("apt-get"):
            rc = self._run(["apt-get", "-y", "upgrade"], check=False).returncode
        debs = self.verified_downloads(self.load_state())
        if debs:
            rc = rc or self._run(["apt-get", "-y", "install", *map(str, debs)], check=False).returncode
        return rc

    def verified_downloads(self, state: UpdateState) -> list[Path]:
        """The downloaded packages of the last signed manifest, checked again just before
        installing; anything else in the cache is never installed."""
        out = []
        for comp in state.components:
            name = component_file(comp) if isinstance(comp, dict) and "url" in comp else ""
            f = self.cache_dir / name
            if name.endswith(".deb") and f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == comp.get("sha256"):
                out.append(f)
        return out
