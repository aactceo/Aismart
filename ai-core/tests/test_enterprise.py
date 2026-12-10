"""Organization policy: signed, enforced over user settings, never rolled back."""
import json
import tempfile
import unittest
from pathlib import Path

from nour_ai import config, enterprise, signing
from nour_ai.router import Answer, Router
from nour_ai.providers.base import Provider

PASS = b"organization passphrase"

POLICY = """
[organization]
name = "وزارة المالية"
support = "الدعم الفني 1234"

[policy]
serial = {serial}
force_private = {private}
audit = true
allowed_cloud = ["gateway"]

[ai]
mode = "prefer_local"

[[cloud]]
name = "gateway"
kind = "openai_compatible"
model = "m"
base_url = "https://ai-gateway.example.internal/v1"

[updates]
manifest_url = "https://updates.example.internal/manifest.json"
"""


def policy(serial=1, private="false"):
    return POLICY.format(serial=serial, private=private).encode()


class PolicyConfigTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def load(self, user_toml, policy_bytes):
        (self.d / "user.toml").write_text(user_toml)
        (self.d / "policy.toml").write_bytes(policy_bytes)
        return config.load([self.d / "user.toml"], policy_path=self.d / "policy.toml")

    def test_policy_wins_over_user(self):
        user = '[ai]\nmode = "prefer_cloud"\n[updates]\nmanifest_url = "https://evil/m.json"\n' \
               '[[cloud]]\nname = "my-own"\nkind = "openai_compatible"\nmodel = "x"\n'
        cfg = self.load(user, policy())
        self.assertEqual(cfg.mode, "prefer_local")
        self.assertEqual(cfg.update_manifest_url, "https://updates.example.internal/manifest.json")
        self.assertEqual([c.name for c in cfg.cloud], ["gateway"])  # the user's own provider is gone
        self.assertTrue(cfg.managed)
        self.assertEqual(cfg.organization["name"], "وزارة المالية")
        self.assertIn("ai", cfg.locked)

    def test_force_private_removes_cloud(self):
        cfg = self.load("", policy(private="true"))
        self.assertEqual(cfg.cloud, [])
        self.assertIn("private", cfg.locked)

    def test_no_policy_is_unmanaged(self):
        cfg = config.load([], policy_path=self.d / "none.toml")
        self.assertFalse(cfg.managed)

    def test_router_force_private(self):
        class P(Provider):
            def __init__(self, name, local):
                self.name, self.is_local = name, local
            def available(self):
                return True
            def chat(self, m, system=None):
                return self.name
        seen = []
        r = Router("prefer_cloud", P("local", True), [P("cloud", False)], lambda: True,
                   force_private=True, on_answer=seen.append)
        self.assertEqual(r.ask([{"role": "user", "content": "x"}]).provider, "local")
        self.assertEqual(seen[0].provider, "local")


class AgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pem, line = signing.generate_keypair(PASS, "org")
        cls.attacker_pem, _ = signing.generate_keypair(PASS, "attacker")
        cls.pub_line = line

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "org.pub").write_text(self.pub_line)
        self.served = {}
        self.restarts = []
        self.agent = enterprise.Agent(self.d / "enterprise.toml", self.d / "org-keys", self.d / "state.json",
                                      self.d / "policy.toml", fetch=self.fetch, restart=lambda: self.restarts.append(1))

    def fetch(self, url):
        if url not in self.served:
            raise OSError("offline")
        return self.served[url]

    def serve(self, raw, pem=None):
        self.served["https://it/policy.toml"] = raw
        self.served["https://it/policy.toml.sig"] = signing.sign(raw, pem or self.pem, PASS)

    def test_enroll_and_apply(self):
        self.serve(policy(1))
        res = self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.assertEqual((res["serial"], res["changed"]), (1, True))
        self.assertEqual((self.d / "policy.toml").read_bytes(), policy(1))
        self.assertEqual(len(self.restarts), 1)
        self.assertFalse(self.agent.apply()["changed"])  # same serial: nothing to do
        self.assertEqual(len(self.restarts), 1)

    def test_newer_policy_replaces(self):
        self.serve(policy(1))
        self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.serve(policy(2, private="true"))
        self.assertTrue(self.agent.apply()["changed"])
        self.assertIn(b"force_private = true", (self.d / "policy.toml").read_bytes())

    def test_rollback_refused(self):
        self.serve(policy(5))
        self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.serve(policy(4))
        with self.assertRaisesRegex(enterprise.PolicyError, "older"):
            self.agent.apply()
        self.assertIn(b"serial = 5", (self.d / "policy.toml").read_bytes())

    def test_forged_policy_refused(self):
        self.serve(policy(1))
        self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.serve(policy(9, private="false"), pem=self.attacker_pem)
        with self.assertRaisesRegex(enterprise.PolicyError, "rejected"):
            self.agent.apply()
        self.assertIn(b"serial = 1", (self.d / "policy.toml").read_bytes())
        self.assertIn("rejected", self.agent.state()["error"])

    def test_offline_keeps_policy(self):
        self.serve(policy(1))
        self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.served.clear()
        with self.assertRaises(enterprise.PolicyError):
            self.agent.apply()
        self.assertTrue((self.d / "policy.toml").exists())

    def test_invalid_policy_refused(self):
        bad = b'[organization]\nname = "x"\n[policy]\nserial = 1\n[ai]\nmode = "everywhere"\n'
        self.serve(bad)
        with self.assertRaisesRegex(enterprise.PolicyError, "invalid setting"):
            self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.assertFalse((self.d / "policy.toml").exists())
        with self.assertRaisesRegex(enterprise.PolicyError, "serial"):
            enterprise.validate(b'[organization]\nname = "x"\n')
        with self.assertRaisesRegex(enterprise.PolicyError, "unknown policy sections"):
            enterprise.validate(b'[organization]\nname = "x"\n[policy]\nserial = 1\n[api]\nlisten = "0.0.0.0:1"\n')

    def test_leave(self):
        self.serve(policy(1))
        self.agent.enroll("https://it/policy.toml", self.d / "org.pub")
        self.agent.leave()
        self.assertFalse((self.d / "policy.toml").exists())
        self.assertIsNone(self.agent.url())


class AuditTests(unittest.TestCase):
    def test_audit_has_no_content(self):
        from nour_ai.daemon import Service
        d = Path(tempfile.mkdtemp())
        cfg = config.Config(organization={"name": "x", "support": ""}, audit=True)
        svc = Service(cfg, updates=object(), audit_log=d / "audit.jsonl")
        svc._audit(Answer("secret answer text", "gateway", False))
        entry = json.loads((d / "audit.jsonl").read_text())
        self.assertEqual((entry["provider"], entry["local"], entry["answer_chars"]), ("gateway", False, 18))
        self.assertNotIn("secret", (d / "audit.jsonl").read_text())
        self.assertEqual(oct((d / "audit.jsonl").stat().st_mode & 0o777), "0o640")
        self.assertEqual(svc.status()["organization"]["name"], "x")


if __name__ == "__main__":
    unittest.main()
