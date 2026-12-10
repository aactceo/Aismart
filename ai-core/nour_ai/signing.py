"""Ed25519 signatures for the Nour update manifest.

HTTPS and the per-file SHA-256 sums only prove that files arrived as the update server sent
them. If that server is compromised, an attacker could serve their own manifest and packages.
So the manifest is signed with a private key that never touches the server (the publisher
keeps it offline), and every Nour machine trusts only the public keys in /etc/nour/keys.

Files:
  *.pub (trusted keys)  one line: "nour-ed25519 <base64 32-byte key> [comment]"
  manifest.json.sig     JSON: {"key_id": "<16 hex>", "signature": "<base64>"}
  private key           PKCS#8 PEM, encrypted with a passphrase
"""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

KEY_PREFIX = "nour-ed25519"
KEYS_DIR = Path("/etc/nour/keys")


class SignatureError(Exception):
    """The manifest is not signed by a trusted key, or the signature is malformed."""


def _crypto():
    # python3-cryptography is part of the system; import late so the rest of Nour works without it.
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    return InvalidSignature, serialization, Ed25519PrivateKey, Ed25519PublicKey


def key_id(raw_public: bytes) -> str:
    return hashlib.sha256(raw_public).hexdigest()[:16]


@dataclass(frozen=True)
class TrustedKey:
    raw: bytes
    comment: str = ""

    @property
    def id(self) -> str:
        return key_id(self.raw)


def parse_public_key(line: str) -> TrustedKey:
    parts = line.strip().split(None, 2)
    if len(parts) < 2 or parts[0] != KEY_PREFIX:
        raise ValueError(f"not a {KEY_PREFIX} public key")
    raw = base64.b64decode(parts[1], validate=True)
    if len(raw) != 32:
        raise ValueError("an Ed25519 public key is 32 bytes")
    return TrustedKey(raw, parts[2] if len(parts) > 2 else "")


def load_trusted_keys(directory: Path = KEYS_DIR) -> list[TrustedKey]:
    """Every *.pub in the directory. Bad files are skipped, never trusted."""
    keys = []
    for f in sorted(Path(directory).glob("*.pub")):
        for line in f.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                try:
                    keys.append(parse_public_key(line))
                except ValueError:
                    pass
    return keys


def generate_keypair(passphrase: bytes, comment: str = "") -> tuple[bytes, str]:
    """Returns (encrypted private key PEM, public key line)."""
    if len(passphrase) < 12:
        raise ValueError("use a passphrase of at least 12 characters")
    _, ser, Priv, _ = _crypto()
    priv = Priv.generate()
    pem = priv.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.BestAvailableEncryption(passphrase))
    raw = priv.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    return pem, f"{KEY_PREFIX} {base64.b64encode(raw).decode()} {comment}".strip() + "\n"


def sign(data: bytes, private_pem: bytes, passphrase: bytes | None) -> bytes:
    """Detached signature over the exact bytes of the manifest."""
    _, ser, Priv, _ = _crypto()
    priv = ser.load_pem_private_key(private_pem, password=passphrase)
    if not isinstance(priv, Priv):
        raise ValueError("not an Ed25519 private key")
    raw = priv.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    sig = {"key_id": key_id(raw), "signature": base64.b64encode(priv.sign(data)).decode()}
    return (json.dumps(sig) + "\n").encode()


def verify(data: bytes, signature_file: bytes, keys: list[TrustedKey]) -> TrustedKey:
    """Return the trusted key that signed `data`, or raise SignatureError."""
    if not keys:
        raise SignatureError("no trusted update keys are installed")
    try:
        sig = json.loads(signature_file)
        kid, blob = str(sig["key_id"]), base64.b64decode(sig["signature"], validate=True)
    except (ValueError, KeyError, TypeError) as e:
        raise SignatureError(f"malformed signature file: {e}") from e
    InvalidSignature, _, _, Pub = _crypto()
    for key in keys:
        if key.id == kid:
            try:
                Pub.from_public_bytes(key.raw).verify(blob, data)
                return key
            except InvalidSignature:
                raise SignatureError("signature does not match the manifest") from None
    raise SignatureError(f"signed by an unknown key ({kid})")
