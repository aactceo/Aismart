"""Answers arrive while they are written, fall back between providers, and stop when the reader leaves."""
import json
import socket
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from nour_ai import config
from nour_ai.providers import LocalProvider
from nour_ai.providers.base import Provider, ProviderError
from nour_ai.router import Router

PIECES = ["مرحبا", " بك", " في", " نور", "."]


class SlowOllama(BaseHTTPRequestHandler):
    """Writes an answer one piece every `gap` seconds, like a model on a modest CPU."""
    gap = 0.3
    cancelled = threading.Event()
    requests = []

    def do_GET(self):
        body = b'{"models":[]}'
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SlowOllama.requests.append(req)
        if not req.get("stream"):
            body = json.dumps({"message": {"content": "".join(PIECES)}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            return self.wfile.write(body)
        self.send_response(200); self.end_headers()
        try:
            for p in PIECES * 4:
                self.wfile.write(json.dumps({"message": {"content": p}, "done": False}).encode() + b"\n")
                self.wfile.flush()
                time.sleep(self.gap)
            self.wfile.write(b'{"done": true}\n')
        except OSError:
            SlowOllama.cancelled.set()

    def log_message(self, *a):
        pass


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Broken(Provider):
    name, is_local = "broken", False

    def chat(self, messages, system=None):
        raise ProviderError("down")


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ollama = serve(SlowOllama)
        cls.local = LocalProvider(f"http://127.0.0.1:{cls.ollama.server_port}", "qwen3:1.7b")

    @classmethod
    def tearDownClass(cls):
        cls.ollama.shutdown()

    def test_local_stream_sends_nour_options(self):
        SlowOllama.gap = 0
        pieces = list(self.local.stream([{"role": "user", "content": "hi"}]))
        self.assertEqual("".join(pieces), "".join(PIECES) * 4)
        req = SlowOllama.requests[-1]
        self.assertTrue(req["stream"])
        self.assertFalse(req["think"])            # qwen3: no hidden reasoning to wait for
        self.assertEqual(req["keep_alive"], "2h")  # the model stays loaded between questions

    def test_router_streams_and_falls_back_before_first_word(self):
        SlowOllama.gap = 0
        r = Router("prefer_cloud", self.local, [Broken()], lambda: True)
        events = list(r.ask_stream([{"role": "user", "content": "hi"}]))
        self.assertEqual(events[0], {"provider": "local:qwen3:1.7b", "local": True})
        self.assertEqual("".join(e.get("text", "") for e in events), "".join(PIECES) * 4)

    def test_router_error_when_nobody_answers(self):
        r = Router("prefer_cloud", LocalProvider("http://127.0.0.1:9", "x"), [Broken()], lambda: True)
        with self.assertRaises(ProviderError):
            list(r.ask_stream([{"role": "user", "content": "hi"}]))


class DaemonStreamTests(unittest.TestCase):
    def setUp(self):
        from nour_ai.daemon import Service, serve as serve_api
        SlowOllama.gap = 0.3
        SlowOllama.cancelled.clear()
        self.ollama = serve(SlowOllama)
        cfg = config.Config(local_url=f"http://127.0.0.1:{self.ollama.server_port}", local_model="qwen3:1.7b",
                            api_listen="127.0.0.1:0", connectivity_hosts=["127.0.0.1:9"])
        self.svc = Service(cfg)
        self.api = serve_api(self.svc)
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.api.server_port}"

    def tearDown(self):
        self.api.shutdown(); self.ollama.shutdown()

    def test_first_words_arrive_before_the_answer_is_finished(self):
        req = urllib.request.Request(self.url + "/ask/stream", json.dumps({"prompt": "مرحبا"}).encode(), method="POST")
        t0 = time.monotonic()
        with urllib.request.urlopen(req) as r:
            first = json.loads(r.readline())
            second = json.loads(r.readline())
            t_first = time.monotonic() - t0
            rest = [json.loads(line) for line in r]
        total = time.monotonic() - t0
        self.assertEqual(first["provider"], "local:qwen3:1.7b")
        self.assertEqual(second["text"], PIECES[0])
        self.assertLess(t_first, 1.0)
        self.assertGreater(total, 4.0)  # 20 pieces at 0.3 s
        self.assertEqual(rest[-1], {"done": True})
        status = json.loads(urllib.request.urlopen(self.url + "/status").read())
        self.assertFalse(status["busy"])
        self.assertIsNotNone(status["idle_seconds"])

    def test_closing_the_connection_stops_the_model(self):
        host, port = "127.0.0.1", self.api.server_port
        body = json.dumps({"prompt": "مرحبا"}).encode()
        s = socket.create_connection((host, port))
        s.sendall(b"POST /ask/stream HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: "
                  + str(len(body)).encode() + b"\r\n\r\n" + body)
        got = b""
        while b"provider" not in got:
            got += s.recv(4096)
        time.sleep(0.5)
        self.assertTrue(json.loads(urllib.request.urlopen(self.url + "/status").read())["busy"])
        s.close()  # the person pressed Stop or closed the window
        self.assertTrue(SlowOllama.cancelled.wait(5), "the model kept writing after the reader left")
        time.sleep(0.5)
        self.assertFalse(json.loads(urllib.request.urlopen(self.url + "/status").read())["busy"])

    def test_archive_waits_while_the_assistant_is_used(self):
        from nour_ai.cli import _assistant_quiet
        cfg = config.Config(api_listen=self.url.removeprefix("http://"))
        self.assertTrue(_assistant_quiet(cfg))  # nobody has asked anything yet
        req = urllib.request.Request(self.url + "/ask/stream", json.dumps({"prompt": "x"}).encode(), method="POST")
        with urllib.request.urlopen(req) as r:
            r.readline()
            self.assertFalse(_assistant_quiet(cfg))  # answering now
        time.sleep(0.3)
        self.assertFalse(_assistant_quiet(cfg))      # just answered
        self.assertTrue(_assistant_quiet(config.Config(api_listen="127.0.0.1:9")))  # service down: go ahead


if __name__ == "__main__":
    unittest.main()
