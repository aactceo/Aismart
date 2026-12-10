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
    PASS = b"correct horse battery"

    @classmethod
    def setUpClass(cls):
        from nour_ai import signing
        cls.pem, line = signing.generate_keypair(cls.PASS, "test")
        cls.keys = [signing.parse_public_key(line)]
        cls.other_pem, _ = signing.generate_keypair(cls.PASS, "attacker")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.blob = b"package-bytes"

    def mgr(self, manifest, run=None, pem=None, sig=None, expires="2099-01-01T00:00:00+00:00", raw=None):
        from nour_ai import signing
        if "version" in manifest:
            manifest = {"expires": expires} | manifest
        data = raw if raw is not None else json.dumps(manifest).encode()
        files = {"https://u/manifest.json": data, "https://u/nour-ai_0.2.0.deb": self.blob,
                 "https://u/manifest.json.sig": sig if sig is not None else
                 signing.sign(json.dumps(manifest).encode(), pem or self.pem, self.PASS)}
        def fetch(url):
            if url not in files:
                raise OSError("offline")
            return files[url]
        noop = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})()
        return UpdateManager("https://u/manifest.json", self.tmp / "state.json", self.tmp / "cache",
                             current_version="0.1.0", fetch=fetch, run=run or noop, keys=self.keys)

    def comp(self, sha):
        return {"name": "nour-ai", "url": "https://u/nour-ai_0.2.0.deb", "sha256": sha}

    def good(self):
        return {"version": "0.2.0", "notes": "x", "components": [self.comp(hashlib.sha256(self.blob).hexdigest())]}

    def test_newer_version_downloaded(self):
        st = self.mgr(self.good()).check()
        self.assertEqual(st.nour_available, "0.2.0", st.error)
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

    # ----- attacks: none of these may lead to a download
    def assertRejected(self, m, why):
        st = m.check()
        self.assertIsNone(st.nour_available)
        self.assertFalse((self.tmp / "cache" / "nour-ai_0.2.0.deb").exists())
        self.assertTrue(st.error.startswith("untrusted:"), st.error)
        self.assertIn(why, st.error)

    def test_unsigned_manifest_rejected(self):
        self.assertRejected(self.mgr(self.good(), sig=b"{}"), "malformed signature")

    def test_unknown_key_rejected(self):
        self.assertRejected(self.mgr(self.good(), pem=self.other_pem), "unknown key")

    def test_tampered_manifest_rejected(self):
        evil = self.good() | {"expires": "2099-01-01T00:00:00+00:00"}
        signed = json.dumps(evil).encode()
        tampered = signed.replace(b"0.2.0", b"9.9.9")
        from nour_ai import signing
        m = self.mgr(evil, raw=tampered, sig=signing.sign(signed, self.pem, self.PASS))
        self.assertRejected(m, "does not match")

    def test_expired_manifest_rejected(self):
        self.assertRejected(self.mgr(self.good(), expires="2020-01-01T00:00:00+00:00"), "expired")

    def test_no_trusted_keys(self):
        m = self.mgr(self.good())
        m.keys = []
        self.assertRejected(m, "no trusted")

    def test_path_in_component_url_rejected(self):
        bad = self.good()
        bad["components"][0]["url"] = "https://u/x/.."
        self.assertRejected(self.mgr(bad), "bad component")

    def test_install_only_verified_packages(self):
        calls = []
        def run(cmd, **k):
            calls.append(cmd)
            return type("R", (), {"returncode": 0, "stdout": ""})()
        m = self.mgr(self.good(), run=run)
        m.check()
        (self.tmp / "cache" / "evil_1.0.deb").write_bytes(b"planted")
        self.assertEqual([p.name for p in m.verified_downloads(m.load_state())], ["nour-ai_0.2.0.deb"])
        (self.tmp / "cache" / "nour-ai_0.2.0.deb").write_bytes(b"swapped after download")
        self.assertEqual(m.verified_downloads(m.load_state()), [])


class ReleaseToolTests(unittest.TestCase):
    def test_keygen_manifest_sign_verify(self):
        import contextlib, io, os
        from unittest import mock
        from nour_ai import release
        d = Path(tempfile.mkdtemp())
        (d / "nour-ai_0.6.0_all.deb").write_bytes(b"deb")
        with mock.patch.dict(os.environ, {"NOUR_SIGNING_PASSPHRASE": "a long passphrase"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            release.main(["keygen", "--out", str(d / "keys"), "--name", "k1"])
            self.assertEqual(oct((d / "keys" / "k1.key").stat().st_mode & 0o777), "0o600")
            out.truncate(0); out.seek(0)
            release.main(["manifest", "--version", "0.6.0", "--base-url", "https://u/stable/",
                          "--notes-ar", "تحسينات", "--notes-en", "Improvements", str(d / "nour-ai_0.6.0_all.deb")])
            (d / "manifest.json").write_text(out.getvalue())
            release.main(["sign", str(d / "manifest.json"), "--key", str(d / "keys" / "k1.key")])
            out.truncate(0); out.seek(0)
            release.main(["verify", str(d / "manifest.json"), "--keys", str(d / "keys")])
            self.assertIn("valid: version 0.6.0", out.getvalue())
            with self.assertRaises(SystemExit):  # refuses to overwrite a key
                release.main(["keygen", "--out", str(d / "keys"), "--name", "k1"])
        (d / "manifest.json").write_text(out.getvalue() + " ")
        with self.assertRaises(SystemExit) as e:
            release.main(["verify", str(d / "manifest.json"), "--keys", str(d / "keys")])
        self.assertIn("NOT VALID", str(e.exception))


class UpdateChannelTests(unittest.TestCase):
    """The whole path: publish -> mirror -> a machine updating from the mirror, over file:// URLs."""

    def test_publish_mirror_update(self):
        import contextlib, io, os
        from unittest import mock
        from nour_ai import release, signing
        d = Path(tempfile.mkdtemp())
        pub, mirror, keys = d / "github", d / "usb", d / "keys"
        pub.mkdir()
        deb = pub / "nour-ai_0.6.0_all.deb"
        deb.write_bytes(b"new nour")
        url = (pub / "manifest.json").as_uri()
        with mock.patch.dict(os.environ, {"NOUR_SIGNING_PASSPHRASE": "a long passphrase"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            release.main(["keygen", "--out", str(keys), "--name", "k"])
            out.truncate(0); out.seek(0)
            release.main(["manifest", "--version", "0.6.0", "--notes-en", "New", str(deb)])
            (pub / "manifest.json").write_text(out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["components"][0]["url"], deb.name)  # relative
            release.main(["sign", str(pub / "manifest.json"), "--key", str(keys / "k.key")])
            release.main(["mirror", "--from", url, "--to", str(mirror), "--keys", str(keys)])
        self.assertEqual((mirror / deb.name).read_bytes(), b"new nour")

        m = UpdateManager((mirror / "manifest.json").as_uri(), d / "state.json", d / "cache",
                          current_version="0.5.0", run=lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})(),
                          keys=signing.load_trusted_keys(keys))
        st = m.check()
        self.assertEqual((st.nour_available, st.error), ("0.6.0", None))
        self.assertTrue(st.downloaded)
        self.assertEqual([p.name for p in m.verified_downloads(st)], [deb.name])

    def test_renew_needs_new_signature(self):
        import contextlib, io, os
        from unittest import mock
        from nour_ai import release
        d = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"NOUR_SIGNING_PASSPHRASE": "a long passphrase"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            release.main(["keygen", "--out", str(d), "--name", "k"])
            out.truncate(0); out.seek(0)
            release.main(["manifest", "--version", "0.6.0", "--days", "1"])
            (d / "manifest.json").write_text(out.getvalue())
            release.main(["sign", str(d / "manifest.json"), "--key", str(d / "k.key")])
            release.main(["renew", str(d / "manifest.json"), "--days", "30"])
            self.assertFalse((d / "manifest.json.sig").exists())
            release.main(["sign", str(d / "manifest.json"), "--key", str(d / "k.key")])
            out.truncate(0); out.seek(0)
            release.main(["verify", str(d / "manifest.json"), "--keys", str(d)])
        self.assertIn("valid: version 0.6.0", out.getvalue())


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
