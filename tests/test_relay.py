import hashlib
import hmac
import http.client
import json
import os
import secrets
import socket
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from vobank_wake import magic, relay

SECRET = "s3cret-" + "k" * 40
MAC = "01:02:03:04:05:06"


def sign_headers(method, path, body=b"", ts=None, nonce=None, secret=SECRET, now=None):
    """Client side of the autopilot-remote scheme, computed independently of relay.py."""
    import time
    ts = str(int(time.time()) if ts is None else ts)
    nonce = nonce or secrets.token_hex(16)
    body_sha = hashlib.sha256(body).hexdigest()
    canonical = "\n".join([method.upper(), path, ts, nonce, body_sha])
    h = {"X-AR-Time": ts, "X-AR-Nonce": nonce,
         "X-AR-Sig": hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()}
    if method.upper() != "GET":
        h["X-AR-Body"] = body_sha
        h["Content-Type"] = "application/json"
    return h


class SigningVectors(unittest.TestCase):
    def test_known_vector(self):
        # Fixed inputs; the expected value is HMAC-SHA256 over "METHOD\nPATH\nTIME\nNONCE\nSHA256(BODY)".
        canonical = "GET\n/api/status\n1700000000\n" + "ab" * 16 + "\n" + hashlib.sha256(b"").hexdigest()
        want = hmac.new(b"tok", canonical.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(relay.signature_h("tok", "get", "/api/status", "1700000000", "ab" * 16, relay.EMPTY_SHA), want)

    def test_reply_vector(self):
        body = b'{"sent": true}'
        want = hmac.new(b"tok", ("reply\n" + "cd" * 16 + "\n200\n" + hashlib.sha256(body).hexdigest()).encode(),
                        hashlib.sha256).hexdigest()
        self.assertEqual(relay.reply_signature("tok", "cd" * 16, 200, body), want)


class ServerCase(unittest.TestCase):
    """A real relay on 127.0.0.1 with a fake UDP listener for wake and a fake TCP listener for the PC."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.udp.settimeout(2)
        self.udp_port = self.udp.getsockname()[1]
        self.tcp = socket.socket()
        self.tcp.bind(("127.0.0.1", 0))
        self.tcp.listen(5)
        self.pc_port = self.tcp.getsockname()[1]
        self.now = 2_000_000_000.0   # a fake clock so skew / rate limit tests need no sleeping
        cfg = {"secret": SECRET, "mac": MAC, "pc_host": "127.0.0.1", "rdp_port": self.pc_port}

        def wake(mac, broadcast):
            magic.send_magic(mac, destinations=[("127.0.0.1", self.udp_port)], count=1, interval=0)

        self.relay = relay.Relay(cfg, wake_fn=wake, clock=lambda: self.now,
                                 wake_log=Path(self.tmp.name) / "wake.log", started=0)
        self.srv = relay.make_server(self.relay, "127.0.0.1", 0)
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(5)
        self.udp.close()
        self.tcp.close()
        self.tmp.cleanup()

    def call(self, method, path, body=b"", headers=None, signed=True, **kw):
        h = sign_headers(method, path, body, ts=int(self.now), **kw) if signed else {}
        h.update(headers or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request(method, path, body=body if method != "GET" else None, headers=h)
            r = c.getresponse()
            data = r.read()
            return r.status, dict(r.getheaders()), data, h
        finally:
            c.close()


class Endpoints(ServerCase):
    def test_status_up_and_signed_reply(self):
        st, hdr, data, h = self.call("GET", "/api/status")
        self.assertEqual(st, 200)
        j = json.loads(data)
        self.assertEqual(j["pc"], "up")
        want = relay.reply_signature(SECRET, h["X-AR-Nonce"], 200, data)
        self.assertEqual(hdr["X-AR-Reply-Sig"], want)

    def test_status_down(self):
        self.tcp.close()   # the fake PC stops listening: connect is refused
        self.relay.status_fn = lambda host, port: False
        st, _, data, _ = self.call("GET", "/api/status")
        self.assertEqual((st, json.loads(data)["pc"]), (200, "down"))
        self.relay.status_fn = lambda host, port: True   # cached for 3 s: still down
        self.assertEqual(json.loads(self.call("GET", "/api/status")[2])["pc"], "down")
        self.now += 4
        self.assertEqual(json.loads(self.call("GET", "/api/status")[2])["pc"], "up")

    def test_wake_sends_packet_and_logs(self):
        st, _, data, _ = self.call("POST", "/api/wake", b"{}")
        self.assertEqual((st, json.loads(data)), (200, {"sent": True}))
        self.assertEqual(self.udp.recvfrom(256)[0], magic.build_packet(MAC))
        log = (Path(self.tmp.name) / "wake.log").read_text()
        self.assertIn("wake from 127.0.0.1", log)

    def test_bad_signature_401(self):
        st, _, data, _ = self.call("GET", "/api/status", secret="wrong-" + "x" * 40)
        self.assertEqual(st, 401)
        self.assertEqual(json.loads(data)["code"], "unauthorized")

    def test_unsigned_401_and_no_wake(self):
        st, *_ = self.call("POST", "/api/wake", b"{}", signed=False, headers={"Content-Type": "application/json"})
        self.assertEqual(st, 401)
        self.udp.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            self.udp.recvfrom(256)

    def test_replay_401(self):
        h = sign_headers("GET", "/api/status", ts=int(self.now))
        for want in (200, 401):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            c.request("GET", "/api/status", headers=h)
            r = c.getresponse()
            r.read()
            c.close()
            self.assertEqual(r.status, want)

    def test_skew(self):
        self.assertEqual(self.call("GET", "/api/status")[0], 200)   # in-window baseline
        h_old = sign_headers("GET", "/api/status", ts=int(self.now) - relay.SIG_WINDOW - 5)
        h_new = sign_headers("GET", "/api/status", ts=int(self.now) + relay.FUTURE_SKEW + 5)
        for h in (h_old, h_new):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            c.request("GET", "/api/status", headers=h)
            r = c.getresponse()
            r.read()
            c.close()
            self.assertEqual(r.status, 401)

    def test_signature_covers_path_and_body(self):
        # a signature made for /api/status does not work on another body for the wake
        h = sign_headers("POST", "/api/wake", b"{}", ts=int(self.now))
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/api/wake", body=b'{"x":1}', headers=h)   # body differs from X-AR-Body
        r = c.getresponse()
        r.read()
        c.close()
        self.assertEqual(r.status, 400)

    def test_rate_limit_429(self):
        for _ in range(relay.WAKE_LIMIT):
            self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 200)
        st, hdr, data, _ = self.call("POST", "/api/wake", b"{}")
        self.assertEqual(st, 429)
        self.assertEqual(json.loads(data)["code"], "rate_limited")
        self.assertIn("Retry-After", hdr)
        self.now += relay.WAKE_WINDOW + 1
        self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 200)

    def test_unknown_path_404(self):
        self.assertEqual(self.call("GET", "/api/nope")[0], 404)
        self.assertEqual(self.call("POST", "/api/shell", b"{}")[0], 404)
        self.assertEqual(self.call("GET", "/../relay.json", signed=False)[0], 404)

    def test_body_size_limit(self):
        big = b"x" * (relay.MAX_BODY + 1)
        self.assertEqual(self.call("POST", "/api/wake", big)[0], 413)

    def test_static_page(self):
        for path, word in (("/", b"<html"), ("/app.js", b"ArSign"), ("/sign.js", b"HMAC"), ("/style.css", b"--bg")):
            st, hdr, data, _ = self.call("GET", path, signed=False)
            self.assertEqual(st, 200, path)
            self.assertIn(word, data)
        self.assertIn("default-src 'self'", hdr.get("Content-Security-Policy", "") or
                      self.call("GET", "/", signed=False)[1]["Content-Security-Policy"])

    def test_started_check(self):
        self.relay.started = self.now   # a restart "now": requests signed within FUTURE_SKEW of it are refused
        self.assertEqual(self.call("GET", "/api/status")[0], 401)


class BindRules(unittest.TestCase):
    def test_refuses_all_interfaces_without_lan(self):
        with self.assertRaises(relay.BindError):
            relay.resolve_bind("0.0.0.0", False, tailscale=lambda: "100.64.0.5")
        with self.assertRaises(relay.BindError):
            relay.resolve_bind("::", False, tailscale=lambda: "100.64.0.5")

    def test_lan_allows(self):
        self.assertEqual(relay.resolve_bind(None, True, tailscale=lambda: None), "0.0.0.0")
        self.assertEqual(relay.resolve_bind("0.0.0.0", True, tailscale=lambda: None), "0.0.0.0")

    def test_default_is_tailscale(self):
        self.assertEqual(relay.resolve_bind(None, False, tailscale=lambda: "100.64.0.5"), "100.64.0.5")

    def test_no_tailscale_refuses(self):
        with self.assertRaises(relay.BindError) as cm:
            relay.resolve_bind(None, False, tailscale=lambda: None)
        self.assertIn("Tailscale", str(cm.exception))

    def test_explicit_bind(self):
        self.assertEqual(relay.resolve_bind("192.168.1.5", False, tailscale=lambda: None), "192.168.1.5")


class ConfigAndCli(unittest.TestCase):
    def test_init_writes_private_config_and_status_reprints(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "relay.json"
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = relay.main(["init", "--mac", "AA-BB-CC-DD-EE-FF", "--pc-host", "100.64.0.9", "--host", "100.64.0.5",
                                 "--config", str(path)])
            self.assertEqual(rc, 0)
            cfg = json.loads(path.read_text())
            self.assertEqual(cfg["mac"], "aa:bb:cc:dd:ee:ff")
            self.assertGreaterEqual(len(cfg["secret"]), 32)
            out = buf.getvalue()
            self.assertIn(f"http://100.64.0.5:8765/#pair={cfg['secret']}", out)
            self.assertIn("vobank-wake://pair?url=http%3A%2F%2F100.64.0.5%3A8765&token=", out)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            # init again keeps the secret; status prints the link again
            with contextlib.redirect_stdout(io.StringIO()):
                relay.main(["init", "--mac", "aa:bb:cc:dd:ee:ff", "--host", "100.64.0.5", "--config", str(path)])
            self.assertEqual(json.loads(path.read_text())["secret"], cfg["secret"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                relay.main(["status", "--config", str(path)])
            self.assertIn(cfg["secret"], buf.getvalue())

    def test_init_bad_mac(self):
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(relay.main(["init", "--mac", "nope", "--config", os.devnull]), 2)

    def test_serve_refuses_0000_without_lan(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "relay.json"
            path.write_text(json.dumps({"mac": MAC, "secret": SECRET}))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = relay.main(["serve", "--bind", "0.0.0.0", "--config", str(path)])
            self.assertEqual(rc, 2)
            self.assertIn("--lan", err.getvalue())


class MainCli(unittest.TestCase):
    def test_wake_command(self):
        from unittest import mock
        from vobank_wake import __main__ as cli
        import contextlib
        import io
        with mock.patch.object(magic, "send_magic", return_value=[("255.255.255.255", 9)]) as m,                 contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["wake", "--mac", MAC, "--broadcast", "192.168.1.255", "--count", "2"]), 0)
        self.assertEqual(m.call_args[0][:2], (MAC, "192.168.1.255"))
        self.assertEqual(m.call_args[1]["count"], 2)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["wake", "--mac", "zz"]), 2)

    def test_unknown_command(self):
        from vobank_wake import __main__ as cli
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["bogus"]), 2)


if __name__ == "__main__":
    unittest.main()
