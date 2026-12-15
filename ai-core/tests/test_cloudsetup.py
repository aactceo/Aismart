"""Turning Claude on and off from Settings: the root helper's file edits and the Hub's checks."""
import os
import stat
import tempfile
import tomllib
import unittest
from pathlib import Path

from nour_ai import config
from nour_ai.cloudsetup import apply, set_mode, set_secret, valid_key
from nour_ai.hub.server import Hub

KEY = "sk-ant-api03-" + "A1b2_C3d4-" * 6

AI_TOML = '''# Nour OS AI configuration.

[ai]
# offline_only : nothing leaves the machine
mode = "prefer_local"

[local]
model = "qwen3:1.7b"

[[cloud]]
name = "claude"
kind = "claude"
model = "claude-opus-5-5"
'''


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.secrets = self.tmp / "secrets.env"
        self.cfg = self.tmp / "ai.toml"
        self.cfg.write_text(AI_TOML)

    def test_key_format(self):
        self.assertTrue(valid_key(KEY))
        for bad in ("", "sk-1234", "sk-ant-short", KEY + "\nEVIL=1", KEY + " x", "sk-ant-" + "a" * 20 + "$(id)"):
            self.assertFalse(valid_key(bad), bad)

    def test_save_keeps_other_secrets_and_is_private(self):
        self.secrets.write_text("OTHER_API_KEY=abc\nANTHROPIC_API_KEY=old\n")
        apply({"key": KEY, "mode": "prefer_cloud"}, self.secrets, self.cfg)
        lines = self.secrets.read_text().splitlines()
        self.assertEqual(lines, ["OTHER_API_KEY=abc", f"ANTHROPIC_API_KEY={KEY}"])
        self.assertEqual(stat.S_IMODE(os.stat(self.secrets).st_mode), 0o600)
        data = tomllib.loads(self.cfg.read_text())
        self.assertEqual(data["ai"]["mode"], "prefer_cloud")
        self.assertEqual(data["cloud"][0]["name"], "claude")       # the rest is untouched
        self.assertIn("# offline_only", self.cfg.read_text())      # comments too
        self.assertEqual(config.load([self.cfg], policy_path=None).mode, "prefer_cloud")

    def test_remove(self):
        set_secret(self.secrets, "ANTHROPIC_API_KEY", KEY)
        apply({"key": "", "mode": "prefer_local"}, self.secrets, self.cfg)
        self.assertNotIn("ANTHROPIC", self.secrets.read_text())
        self.assertEqual(tomllib.loads(self.cfg.read_text())["ai"]["mode"], "prefer_local")

    def test_bad_input_changes_nothing(self):
        self.secrets.write_text("ANTHROPIC_API_KEY=old\n")
        with self.assertRaises(ValueError):
            apply({"key": "not-a-key", "mode": "prefer_cloud"}, self.secrets, self.cfg)
        with self.assertRaises(ValueError):
            set_mode(self.cfg, "everything")
        self.assertEqual(self.secrets.read_text(), "ANTHROPIC_API_KEY=old\n")
        self.assertEqual(tomllib.loads(self.cfg.read_text())["ai"]["mode"], "prefer_local")

    def test_mode_added_when_missing(self):
        self.cfg.write_text('[local]\nmodel = "x"\n')
        set_mode(self.cfg, "prefer_cloud")
        self.assertEqual(tomllib.loads(self.cfg.read_text())["ai"]["mode"], "prefer_cloud")


class HubCloudSetupTests(unittest.TestCase):
    def make(self, status, check=None):
        calls = []
        hub = Hub.__new__(Hub)  # only what cloud_setup uses
        hub._daemon = lambda path, body=None, timeout=0: status
        hub.key_checker = check or (lambda key: None)
        hub.privileged = lambda req: calls.append(req) or {"ok": True}
        return hub, calls

    def test_checks_then_saves(self):
        hub, calls = self.make({"locked": [], "cloud": []})
        r = hub.cloud_setup({"key": KEY, "prefer_cloud": True})
        self.assertTrue(r["ok"])
        self.assertEqual(calls, [{"key": KEY, "mode": "prefer_cloud"}])

    def test_wrong_key_is_not_saved(self):
        hub, calls = self.make({"locked": []}, check=lambda key: "invalid_key")
        self.assertEqual(hub.cloud_setup({"key": KEY})["error"], "invalid_key")
        self.assertEqual(hub.cloud_setup({"key": "hello"})["error"], "invalid_key_format")
        self.assertEqual(calls, [])

    def test_organization_policy_wins(self):
        for status in ({"force_private": True}, {"locked": ["cloud"]}, {"locked": ["ai"]}):
            hub, calls = self.make(status)
            self.assertEqual(hub.cloud_setup({"key": KEY})["error"], "locked")
            self.assertEqual(calls, [])

    def test_turn_off(self):
        hub, calls = self.make({"locked": []})
        hub.cloud_setup({"remove": True})
        self.assertEqual(calls, [{"key": "", "mode": "prefer_local"}])


if __name__ == "__main__":
    unittest.main()
