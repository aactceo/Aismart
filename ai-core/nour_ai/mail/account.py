"""Mail accounts: server settings (no password) in ~/.config/nour/mail.toml, the password in the
desktop keyring (libsecret, through secret-tool) or, without one, in a file only the user can read."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
ACCOUNT_FILE = CONFIG_HOME / "nour" / "mail.toml"
SECRET_FILE = DATA_HOME / "nour" / "mail-secret.json"
EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")

# Well-known providers. "note" tells the user what the provider needs.
#   app_password: the provider refuses the normal password from mail programs; make an app password.
#   oauth: the provider accepts only its own sign-in (OAuth), which Nour Mail does not support yet.
_GOOGLE = ("imap.gmail.com", 993, "smtp.gmail.com", 465, "ssl", "app_password")
_MS = ("outlook.office365.com", 993, "smtp-mail.outlook.com", 587, "starttls", "oauth")
_APPLE = ("imap.mail.me.com", 993, "smtp.mail.me.com", 587, "starttls", "app_password")
PRESETS = {
    "gmail.com": _GOOGLE, "googlemail.com": _GOOGLE,
    "outlook.com": _MS, "hotmail.com": _MS, "live.com": _MS, "msn.com": _MS,
    "icloud.com": _APPLE, "me.com": _APPLE, "mac.com": _APPLE,
    "yahoo.com": ("imap.mail.yahoo.com", 993, "smtp.mail.yahoo.com", 465, "ssl", "app_password"),
    "zoho.com": ("imap.zoho.com", 993, "smtp.zoho.com", 465, "ssl", ""),
    "yandex.com": ("imap.yandex.com", 993, "smtp.yandex.com", 465, "ssl", "app_password"),
    "gmx.com": ("imap.gmx.com", 993, "mail.gmx.com", 465, "ssl", ""),
}
SECURITY = ("ssl", "starttls")


class AccountError(ValueError):
    pass


@dataclass
class Account:
    email: str
    name: str = ""
    imap_host: str = ""
    imap_port: int = 993
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = "ssl"   # "ssl" (port 465) or "starttls" (port 587)
    username: str = ""           # defaults to the address

    @property
    def login(self) -> str:
        return self.username or self.email

    @property
    def domain(self) -> str:
        return self.email.rsplit("@", 1)[-1].lower()


def guess(email: str, org: dict | None = None) -> tuple[Account, str]:
    """Server settings for an address: the organization's mail server if the policy sets one,
    a known provider, or the usual imap./smtp. names of the domain. Returns (account, note)."""
    email = email.strip()
    if not EMAIL_RE.match(email):
        raise AccountError("invalid email address")
    domain = email.rsplit("@", 1)[1].lower()
    org = org or {}
    if org.get("imap_host") and (not org.get("domain") or org["domain"].lower() == domain):
        return Account(email, imap_host=org["imap_host"], imap_port=int(org.get("imap_port", 993)),
                       smtp_host=org.get("smtp_host", org["imap_host"]), smtp_port=int(org.get("smtp_port", 465)),
                       smtp_security=org.get("smtp_security", "ssl")), "organization"
    if domain in PRESETS:
        ih, ip, sh, sp, sec, note = PRESETS[domain]
        return Account(email, imap_host=ih, imap_port=ip, smtp_host=sh, smtp_port=sp, smtp_security=sec), note
    return Account(email, imap_host=f"imap.{domain}", smtp_host=f"smtp.{domain}"), ""


def validate(acc: Account) -> Account:
    if not EMAIL_RE.match(acc.email):
        raise AccountError("invalid email address")
    host = re.compile(r"^[A-Za-z0-9.-]+$")
    if not host.match(acc.imap_host or "") or not host.match(acc.smtp_host or ""):
        raise AccountError("invalid server name")
    if acc.smtp_security not in SECURITY:
        raise AccountError("smtp_security must be ssl or starttls")
    acc.imap_port, acc.smtp_port = int(acc.imap_port), int(acc.smtp_port)
    if not (0 < acc.imap_port < 65536 and 0 < acc.smtp_port < 65536):
        raise AccountError("invalid port")
    acc.name = str(acc.name or "")[:120]
    return acc


def load(path: Path = ACCOUNT_FILE) -> Account | None:
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh).get("account")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    if not data or not data.get("email"):
        return None
    fields = Account.__dataclass_fields__
    return Account(**{k: v for k, v in data.items() if k in fields})


def save(acc: Account, path: Path = ACCOUNT_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["[account]"] + [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in asdict(acc).items()]
    path.write_text("\n".join(lines) + "\n")


def remove(path: Path = ACCOUNT_FILE) -> None:
    path.unlink(missing_ok=True)


class Secrets:
    """The password: the desktop keyring when secret-tool is installed, otherwise a 0600 file."""

    def __init__(self, path: Path = SECRET_FILE, use_keyring: bool | None = None):
        self.path = path
        self.keyring = bool(shutil.which("secret-tool")) if use_keyring is None else use_keyring

    def _attrs(self, email: str) -> list[str]:
        return ["service", "nour-mail", "account", email]

    def set(self, email: str, password: str) -> None:
        if self.keyring:
            r = subprocess.run(["secret-tool", "store", "--label", f"Nour Mail ({email})", *self._attrs(email)],
                               input=password.encode(), capture_output=True, timeout=20)
            if r.returncode == 0:
                return
        data = self._read()
        data[email] = password
        self._write(data)

    def get(self, email: str) -> str | None:
        if self.keyring:
            try:
                r = subprocess.run(["secret-tool", "lookup", *self._attrs(email)], capture_output=True, timeout=20)
                if r.returncode == 0 and r.stdout:
                    return r.stdout.decode()
            except (OSError, subprocess.TimeoutExpired):
                pass
        return self._read().get(email)

    def delete(self, email: str) -> None:
        if self.keyring:
            subprocess.run(["secret-tool", "clear", *self._attrs(email)], capture_output=True, timeout=20)
        data = self._read()
        if data.pop(email, None) is not None:
            self._write(data)

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        os.chmod(self.path, 0o600)
