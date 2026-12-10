"""nour-release: the publisher's tool for signed Nour updates. Run it on a trusted computer,
not on the update server: the private key must never be stored where the manifest is served.

  nour-release keygen --out ~/nour-keys --name nour-2026
  nour-release manifest --version 0.6.0 --base-url https://updates.example/stable/ \\
      --notes-ar "..." --notes-en "..." --days 30 dist/*.deb > manifest.json
  nour-release sign manifest.json --key ~/nour-keys/nour-2026.key      # writes manifest.json.sig
  nour-release verify manifest.json --keys distro/keys

The passphrase is read from NOUR_SIGNING_PASSPHRASE if set (for CI secrets), otherwise asked.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

from . import signing
from .updates import UntrustedManifest, parse_manifest


def _passphrase(confirm: bool = False) -> bytes:
    env = os.environ.get("NOUR_SIGNING_PASSPHRASE")
    if env:
        return env.encode()
    p = getpass.getpass("Signing key passphrase: ")
    if confirm and p != getpass.getpass("Repeat passphrase: "):
        sys.exit("passphrases do not match")
    return p.encode()


def cmd_keygen(a):
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    key, pub = out / f"{a.name}.key", out / f"{a.name}.pub"
    if key.exists():
        sys.exit(f"{key} already exists; refusing to overwrite a signing key")
    pem, line = signing.generate_keypair(_passphrase(confirm=True), a.name)
    fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(pem)
    pub.write_text(line)
    print(f"private key: {key}  (keep it offline, with a backup; never commit it)")
    print(f"public key:  {pub}  (copy into distro/keys/ so every Nour system trusts it)")
    print(f"key id:      {signing.parse_public_key(line).id}")


def cmd_manifest(a):
    comps = []
    for f in map(Path, a.files):
        comps.append({"name": f.name.split("_")[0], "url": urljoin(a.base_url, f.name),
                      "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "size": f.stat().st_size})
    notes = {k: v for k, v in (("ar", a.notes_ar), ("en", a.notes_en)) if v}
    manifest = {
        "version": a.version,
        "released": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # Machines ignore the manifest after this date, so it must be re-signed regularly.
        "expires": (datetime.now(timezone.utc) + timedelta(days=a.days)).isoformat(timespec="seconds"),
        "notes": notes,
        "components": comps,
    }
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def cmd_sign(a):
    data = Path(a.manifest).read_bytes()
    json.loads(data)  # refuse to sign something that is not JSON
    sig = signing.sign(data, Path(a.key).expanduser().read_bytes(), _passphrase())
    out = Path(a.manifest + ".sig")
    out.write_bytes(sig)
    print(f"signed: {out}")


def cmd_verify(a):
    keys = signing.load_trusted_keys(Path(a.keys))
    data = Path(a.manifest).read_bytes()
    try:
        m = parse_manifest(data, Path(a.manifest + ".sig").read_bytes(), keys,
                           datetime.now(timezone.utc).timestamp())
    except (UntrustedManifest, OSError) as e:
        sys.exit(f"NOT VALID: {e}")
    print(f"valid: version {m['version']}, expires {m['expires']}, {len(m.get('components', []))} components")


def main(argv=None):
    p = argparse.ArgumentParser(prog="nour-release", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="create a signing key pair")
    k.add_argument("--out", required=True)
    k.add_argument("--name", default="nour-release")
    m = sub.add_parser("manifest", help="write a manifest for the given packages")
    m.add_argument("--version", required=True)
    m.add_argument("--base-url", required=True, help="where the packages will be served (ends with /)")
    m.add_argument("--notes-ar", default="")
    m.add_argument("--notes-en", default="")
    m.add_argument("--days", type=int, default=30, help="validity in days (default 30)")
    m.add_argument("files", nargs="*")
    s = sub.add_parser("sign", help="sign a manifest")
    s.add_argument("manifest")
    s.add_argument("--key", required=True)
    v = sub.add_parser("verify", help="check a manifest the way Nour machines do")
    v.add_argument("manifest")
    v.add_argument("--keys", default=str(signing.KEYS_DIR))
    a = p.parse_args(argv)
    {"keygen": cmd_keygen, "manifest": cmd_manifest, "sign": cmd_sign, "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    main()
