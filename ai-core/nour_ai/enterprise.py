"""nour-enterprise: central management of Nour machines by an organization.

The organization's IT department writes one policy file (policy.toml), signs it with its own
key, and serves it from any web server on its network (or a shared folder). Enrolled machines
pull it every hour (nour-policy.timer), check the signature against the organization's public
key, and install it as /etc/nour/policy.toml, which overrides every other setting.

Policy file (same sections as ai.toml, plus [organization] and [policy]):

    [organization]
    name = "وزارة المالية"
    support = "الدعم الفني: 1234"

    [policy]
    serial = 7               # must grow with every change: older policies are refused
    force_private = true     # nothing leaves the machine
    audit = true             # log which AI service answered (never the content)
    allowed_cloud = ["gateway"]

    [ai]
    mode = "prefer_local"

    [[cloud]]                # the organization's AI gateway holds the API keys, machines hold none
    name = "gateway"
    kind = "claude"
    model = "claude-opus-5-5"
    base_url = "https://ai-gateway.example.internal"

    [updates]
    manifest_url = "https://updates.example.internal/nour/manifest.json"

IT side:   nour-release keygen --out ~/org-keys --name org        (same key tool as updates)
           nour-enterprise sign policy.toml --key ~/org-keys/org.key
Machines:  sudo nour-enterprise enroll --url https://it.example.internal/nour/policy.toml --key org.pub

A policy governs Nour (its assistant, archive, cloud access and updates). It is not a lock-down
of the whole computer: that stays the job of normal user accounts and permissions.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

from . import config, signing

ENROLLMENT = Path("/etc/nour/enterprise.toml")
ORG_KEYS = Path("/etc/nour/org-keys")
STATE = Path("/var/lib/nour/enterprise.json")


class PolicyError(Exception):
    pass


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def validate(raw: bytes) -> dict:
    """Parse and check a policy without applying it."""
    try:
        policy = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise PolicyError(f"not valid TOML: {e}") from e
    if not str(policy.get("organization", {}).get("name", "")).strip():
        raise PolicyError("[organization] name is required")
    serial = policy.get("policy", {}).get("serial")
    if not isinstance(serial, int) or serial < 1:
        raise PolicyError("[policy] serial must be a positive whole number")
    try:
        config.apply_policy(config.Config(), policy)
    except (ValueError, TypeError) as e:
        raise PolicyError(f"invalid setting: {e}") from e
    return policy


class Agent:
    def __init__(self, enrollment: Path = ENROLLMENT, org_keys: Path = ORG_KEYS, state: Path = STATE,
                 policy_path: Path = config.POLICY, fetch=_fetch, restart=None):
        self.enrollment = enrollment
        self.org_keys = org_keys
        self.state_path = state
        self.policy_path = policy_path
        self._fetch = fetch
        self._restart = restart or self._restart_service

    @staticmethod
    def _restart_service() -> None:
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "try-restart", "nour-ai.service"], check=False)

    def state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {}

    def _save_state(self, **kw) -> None:
        st = self.state() | kw
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2))

    def url(self) -> str | None:
        try:
            with self.enrollment.open("rb") as fh:
                return tomllib.load(fh).get("enterprise", {}).get("policy_url")
        except (OSError, tomllib.TOMLDecodeError):
            return None

    def enroll(self, url: str, key_file: Path) -> dict:
        key_line = Path(key_file).read_text().strip()
        signing.parse_public_key(key_line)  # refuse anything that is not a public key
        self.org_keys.mkdir(parents=True, exist_ok=True)
        (self.org_keys / "org.pub").write_text(key_line + "\n")
        self.enrollment.parent.mkdir(parents=True, exist_ok=True)
        self.enrollment.write_text(f"[enterprise]\npolicy_url = {json.dumps(url)}\n")
        return self.apply()

    def apply(self) -> dict:
        """Fetch, verify and install the policy. On any problem the current policy stays."""
        url = self.url()
        if not url:
            raise PolicyError("this machine is not enrolled")
        try:
            raw, sig = self._fetch(url), self._fetch(url + ".sig")
        except OSError as e:  # offline or server down: keep the current policy, try later
            self._save_state(checked_at=time.time(), error=f"fetch: {e}")
            raise PolicyError(f"could not fetch the policy: {e}") from e
        try:
            signing.verify(raw, sig, signing.load_trusted_keys(self.org_keys))
            policy = validate(raw)
        except (signing.SignatureError, PolicyError) as e:
            self._save_state(checked_at=time.time(), error=f"rejected: {e}")
            raise PolicyError(f"policy rejected: {e}") from e
        serial = policy["policy"]["serial"]
        current = self.state().get("serial", 0)
        if serial < current:  # an old policy replayed, e.g. one that still allowed the cloud
            self._save_state(checked_at=time.time(), error=f"rejected: serial {serial} is older than {current}")
            raise PolicyError(f"policy rejected: serial {serial} is older than the installed {current}")
        changed = serial > current or not self.policy_path.exists()
        if changed:
            tmp = self.policy_path.with_suffix(".tmp")
            self.policy_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(raw)
            os.chmod(tmp, 0o644)
            os.replace(tmp, self.policy_path)  # atomic: readers see the old or the new file
        self._save_state(checked_at=time.time(), error=None, serial=serial,
                         organization=policy["organization"]["name"])
        if changed:
            self._restart()
        return {"serial": serial, "organization": policy["organization"]["name"], "changed": changed}

    def leave(self) -> None:
        for f in (self.enrollment, self.policy_path, self.org_keys / "org.pub", self.state_path):
            f.unlink(missing_ok=True)
        self._restart()


def main(argv=None):
    p = argparse.ArgumentParser(prog="nour-enterprise", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("enroll", help="put this machine under the organization's policy (root)")
    e.add_argument("--url", required=True, help="URL of policy.toml (https:// or file://)")
    e.add_argument("--key", required=True, help="the organization's public key (.pub)")
    sub.add_parser("apply", help="fetch and apply the current policy now (root)")
    sub.add_parser("status", help="show enrollment and the policy in force")
    sub.add_parser("leave", help="remove this machine from management (root)")
    c = sub.add_parser("check", help="IT: validate a policy file")
    c.add_argument("policy")
    s = sub.add_parser("sign", help="IT: sign a policy file (writes policy.toml.sig)")
    s.add_argument("policy")
    s.add_argument("--key", required=True)
    a = p.parse_args(argv)
    agent = Agent()

    if a.cmd in ("enroll", "apply", "leave") and os.geteuid() != 0:
        sys.exit("this needs administrator rights (sudo)")
    try:
        if a.cmd == "enroll":
            print(json.dumps(agent.enroll(a.url, Path(a.key)), ensure_ascii=False))
        elif a.cmd == "apply":
            print(json.dumps(agent.apply(), ensure_ascii=False))
        elif a.cmd == "leave":
            agent.leave()
            print("left management")
        elif a.cmd == "status":
            print(json.dumps({"enrolled": bool(agent.url()), "policy_url": agent.url()} | agent.state(),
                             ensure_ascii=False, indent=2))
        elif a.cmd == "check":
            pol = validate(Path(a.policy).read_bytes())
            print(f"valid: {pol['organization']['name']}, serial {pol['policy']['serial']}")
        elif a.cmd == "sign":
            from .release import _passphrase
            raw = Path(a.policy).read_bytes()
            validate(raw)  # never sign a broken policy
            Path(a.policy + ".sig").write_bytes(signing.sign(raw, Path(a.key).expanduser().read_bytes(), _passphrase()))
            print(f"signed: {a.policy}.sig")
    except (PolicyError, ValueError, OSError) as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
