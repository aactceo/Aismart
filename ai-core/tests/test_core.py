import hashlib
import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nour_ai import config
from nour_ai.connectivity import ConnectivityMonitor
from nour_ai.providers.base import Provider, ProviderError
from nour_ai.router import Router
from nour_ai.updates import UpdateManager


class Fake(Provider):
    def __init__(self, name, local=False, fail=False, ready=True):
        self.name, self.is_local, self.fail, self.ready, self.calls = name, local, fail, ready, 0

    def available(self):
        return self.ready

    def chat(self, messages, system=None):
        self.calls += 1
        if self.fail:
            raise ProviderError("down")
        return f"from {self.name}"


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.local, self.claude = Fake("local", local=True), Fake("claude")

    def r(self, mode, online=True):
        return Router(mode, self.local, [self.claude], lambda: online)

    def test_offline_always_local(self):
        self.assertEqual(self.r("prefer_cloud", online=False).ask([]).provider, "local")
        self.assertEqual(self.claude.calls, 0)

    def test_offline_only_mode_never_uses_cloud(self):
        self.assertEqual(self.r("offline_only").candidates(prefer="claude"), [self.local])

    def test_private_request_stays_local(self):
        self.assertEqual(self.r("prefer_cloud").candidates(private=True), [self.local])

    def test_prefer_cloud_when_online(self):
        self.assertEqual(self.r("prefer_cloud").ask([]).provider, "claude")

    def test_prefer_local_falls_back_to_cloud(self):
        self.local.fail = True
        ans = self.r("prefer_local").ask([])
        self.assertEqual(ans.provider, "claude")
        self.assertFalse(ans.local)

    def test_cloud_failure_falls_back_to_local(self):
        self.claude.fail = True
        self.assertEqual(self.r("prefer_cloud").ask([]).provider, "local")

    def test_unconfigured_cloud_is_skipped(self):
        self.claude.ready = False
        self.assertEqual(self.r("prefer_cloud").candidates(), [self.local])

    def test_all_fail(self):
        self.local.fail = self.claude.fail = True
        with self.assertRaises(ProviderError):
            self.r("prefer_local").ask([])


class ConnectivityTests(unittest.TestCase):
    def test_fires_once_per_transition(self):
        seq, fired = iter([False, True, True, False, True]), []
        m = ConnectivityMonitor(lambda: next(seq), on_online=lambda: fired.append(1))
        for _ in range(5):
            m.poll()
        self.assertEqual(len(fired), 2)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.blob = b"package-bytes"

    def mgr(self, manifest, run=None):
        files = {"https://u/manifest.json": json.dumps(manifest).encode(), "https://u/nour-ai_0.2.0.deb": self.blob}
        def fetch(url):
            if url not in files:
                raise OSError("offline")
            return files[url]
        noop = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})()
        return UpdateManager("https://u/manifest.json", self.tmp / "state.json", self.tmp / "cache",
                             current_version="0.1.0", fetch=fetch, run=run or noop)

    def comp(self, sha):
        return {"name": "nour-ai", "url": "https://u/nour-ai_0.2.0.deb", "sha256": sha}

    def test_newer_version_downloaded(self):
        st = self.mgr({"version": "0.2.0", "notes": "x",
                       "components": [self.comp(hashlib.sha256(self.blob).hexdigest())]}).check()
        self.assertEqual(st.nour_available, "0.2.0")
        self.assertTrue(st.downloaded)
        self.assertTrue((self.tmp / "cache" / "nour-ai_0.2.0.deb").exists())

    def test_bad_checksum_rejected(self):
        st = self.mgr({"version": "0.2.0", "components": [self.comp("0" * 64)]}).check()
        self.assertFalse(st.downloaded)
        self.assertFalse((self.tmp / "cache" / "nour-ai_0.2.0.deb").exists())
        self.assertIn("checksum", st.error)

    def test_same_version_no_update(self):
        self.assertIsNone(self.mgr({"version": "0.1.0"}).check().nour_available)

    def test_offline_records_error(self):
        m = self.mgr({})
        m.manifest_url = "https://nowhere"
        st = m.check()
        self.assertIn("manifest", st.error)
        self.assertEqual(m.load_state().error, st.error)


class ConfigTests(unittest.TestCase):
    def test_parse(self):
        p = Path(tempfile.mkdtemp()) / "ai.toml"
        p.write_text('[ai]\nmode="offline_only"\n[[cloud]]\nname="claude"\nkind="claude"\nmodel="claude-opus-5-5"\n')
        cfg = config.load([p])
        self.assertEqual(cfg.mode, "offline_only")
        self.assertEqual(cfg.cloud[0].model, "claude-opus-5-5")

    def test_bad_mode(self):
        p = Path(tempfile.mkdtemp()) / "ai.toml"
        p.write_text('[ai]\nmode="sometimes"\n')
        with self.assertRaises(ValueError):
            config.load([p])


class FakeOllama(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"models":[]}')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = json.dumps({"message": {"role": "assistant", "content": "مرحبا: " + body["messages"][-1]["content"]}})
        self.send_response(200); self.end_headers(); self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


class DaemonEndToEnd(unittest.TestCase):
    def test_ask_through_api_offline(self):
        from nour_ai.daemon import Service, serve
        ollama = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=ollama.serve_forever, daemon=True).start()
        cfg = config.Config(mode="prefer_cloud", local_url=f"http://127.0.0.1:{ollama.server_port}",
                            api_listen="127.0.0.1:0", connectivity_hosts=["127.0.0.1:9"])
        svc = Service(cfg)
        svc.monitor.poll()  # nothing listens on port 9: offline
        api = serve(svc)
        threading.Thread(target=api.serve_forever, daemon=True).start()
        req = urllib.request.Request(f"http://127.0.0.1:{api.server_port}/ask",
                                     data=json.dumps({"prompt": "اختبار"}).encode(), method="POST")
        res = json.loads(urllib.request.urlopen(req).read())
        self.assertEqual(res["text"], "مرحبا: اختبار")
        self.assertTrue(res["local"])
        status = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{api.server_port}/status").read())
        self.assertFalse(status["online"])
        self.assertTrue(status["local_ready"])
        api.shutdown(); ollama.shutdown()

    def test_rejects_non_loopback(self):
        from nour_ai.daemon import Service, serve
        with self.assertRaises(SystemExit):
            serve(Service(config.Config(api_listen="0.0.0.0:8765")))


class ClaudeProviderTests(unittest.TestCase):
    def test_builds_and_reports_missing_key(self):
        import os
        from nour_ai.providers import build
        os.environ.pop("NOUR_TEST_KEY", None)
        p = build(config.CloudProvider(name="claude", kind="claude", model="claude-opus-5-5", api_key_env="NOUR_TEST_KEY"))
        self.assertFalse(p.available())


class I18nTests(unittest.TestCase):
    def test_language_follows_locale(self):
        from unittest import mock
        from nour_ai import i18n
        with mock.patch.dict("os.environ", {"LANGUAGE": "", "LC_ALL": "", "LC_MESSAGES": "", "NOUR_LANG": "", "LANG": "en_US.UTF-8"}):
            self.assertEqual(i18n.tr("نعم", "yes"), "yes")
            self.assertEqual(i18n.join(["a", "b"]), "a, b")
        with mock.patch.dict("os.environ", {"LANGUAGE": "ar:en_US", "LANG": "en_US.UTF-8"}):
            self.assertEqual(i18n.tr("نعم", "yes"), "نعم")
        with mock.patch.dict("os.environ", {"LANGUAGE": "", "LC_ALL": "", "LC_MESSAGES": "", "NOUR_LANG": "", "LANG": "C"}):
            self.assertEqual(i18n.lang(), "ar")


if __name__ == "__main__":
    unittest.main()
