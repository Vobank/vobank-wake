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


def mock_patch(obj, name, value):
    from unittest import mock
    return mock.patch.object(obj, name, value)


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

    def _raw(self, h):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/status", headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data) if data else {}

    def test_replay_reasons_are_per_request(self):
        good = sign_headers("GET", "/api/status", ts=int(self.now))
        self.assertEqual(self._raw(good)[0], 200)
        st, j = self._raw(good)   # valid signature, used nonce
        self.assertEqual((st, j["code"]), (401, "replay"))
        # forged signature carrying the used nonce: not a replay
        forged = sign_headers("GET", "/api/status", ts=int(self.now), nonce=good["X-AR-Nonce"],
                              secret="wrong-" + "x" * 40)
        st, j = self._raw(forged)
        self.assertEqual((st, j["code"]), (401, "unauthorized"))
        # direct: reasons come back per call
        hh = sign_headers("GET", "/api/status", ts=int(self.now))
        self.assertIsNone(self.relay.verify("GET", "/api/status", hh, relay.EMPTY_SHA, self.now))
        self.assertEqual(self.relay.verify("GET", "/api/status", hh, relay.EMPTY_SHA, self.now), "replay")
        self.assertEqual(self.relay.verify("GET", "/api/status", forged, relay.EMPTY_SHA, self.now), "bad")
        self.assertFalse(hasattr(self.relay, "replayed"))

    def test_parallel_requests_do_not_mix_reasons(self):
        used = sign_headers("GET", "/api/status", ts=int(self.now))
        self.assertEqual(self._raw(used)[0], 200)
        bad = sign_headers("GET", "/api/status", ts=int(self.now), secret="wrong-" + "x" * 40)
        out = []

        def go(h, want):
            for _ in range(10):
                out.append((want, self._raw(h)[1].get("code")))
        ts = [threading.Thread(target=go, args=(used, "replay")), threading.Thread(target=go, args=(bad, "unauthorized"))]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        self.assertEqual(len(out), 20)
        self.assertTrue(all(w == c for w, c in out), out)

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

    def test_just_started_is_distinct_from_unauthorized(self):
        self.relay.started = self.now   # a restart "now": requests signed within FUTURE_SKEW of it are refused
        st, hdr, data, h = self.call("GET", "/api/status")
        self.assertEqual(st, 503)
        j = json.loads(data)
        self.assertEqual(j["code"], "just_started")
        self.assertIn("try again", j["error"])
        self.assertEqual(hdr["Retry-After"], str(relay.FUTURE_SKEW + 1))
        self.assertEqual(hdr["X-AR-Reply-Sig"], relay.reply_signature(SECRET, h["X-AR-Nonce"], 503, data))
        # the nonce was not consumed, and a wrong signature is still a plain 401
        st, _, data, _ = self.call("GET", "/api/status", secret="wrong-" + "x" * 40)
        self.assertEqual((st, json.loads(data)["code"]), (401, "unauthorized"))
        self.now += relay.FUTURE_SKEW + 2   # the clock moves on: signed requests are accepted again
        self.assertEqual(self.call("GET", "/api/status")[0], 200)

    def test_just_started_wake_sends_nothing(self):
        self.relay.started = self.now
        self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 503)
        self.udp.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            self.udp.recvfrom(256)

    def test_wake_first_packet_failure_is_502_and_logged(self):
        def broken(mac, broadcast):
            raise OSError("Network is unreachable")
        self.relay.wake_fn = broken
        st, _, data, _ = self.call("POST", "/api/wake", b"{}")
        self.assertEqual(st, 502)
        j = json.loads(data)
        self.assertIs(j["sent"], False)
        self.assertIn("Network is unreachable", j["error"])
        self.assertIn("FAILED: Network is unreachable", (Path(self.tmp.name) / "wake.log").read_text())
        # a failed send does not use up the rate limit
        for _ in range(relay.WAKE_LIMIT + 2):
            self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 502)

    def test_default_wake_sends_first_packet_before_returning(self):
        sent = []
        real = magic.send_magic

        def fake(mac, broadcast="", count=3, interval=1.0, **kw):
            sent.append(count)
            return []
        r = relay.Relay({"secret": SECRET, "mac": MAC}, wake_log=Path(self.tmp.name) / "w2.log", started=0)
        import time as _t
        real_sleep = _t.sleep
        with mock_patch(magic, "send_magic", fake), mock_patch(relay.time, "sleep", lambda s: None):
            r._default_wake(r.mac, "255.255.255.255")
            self.assertEqual(sent[0], 1)   # synchronous: already sent when the call returns
            for _ in range(100):
                if len(sent) == 2:
                    break
                real_sleep(0.01)
        self.assertEqual(sent, [1, 2])
        self.assertIs(magic.send_magic, real)

    def test_default_wake_first_send_error_propagates_later_errors_logged(self):
        calls = []

        def fake(mac, broadcast="", count=3, interval=1.0, **kw):
            calls.append(count)
            raise OSError("no route")
        log = Path(self.tmp.name) / "w3.log"
        r = relay.Relay({"secret": SECRET, "mac": MAC}, wake_log=log, started=0)
        with mock_patch(magic, "send_magic", fake):
            with self.assertRaises(OSError):
                r._default_wake(r.mac, "255.255.255.255")
        self.assertEqual(calls, [1])
        self.assertFalse(log.exists())   # nothing logged here: try_wake logs the failure it re-raises

    def test_second_bind_on_same_port_fails(self):
        port = self.srv.server_address[1]
        with self.assertRaises(OSError):
            relay.make_server(self.relay, "127.0.0.1", port)

    def test_serve_busy_port_clear_error(self):
        import contextlib
        import io
        port = self.srv.server_address[1]
        path = Path(self.tmp.name) / "busy.json"
        path.write_text(json.dumps({"mac": MAC, "secret": SECRET}))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = relay.main(["serve", "--bind", "127.0.0.1", "--port", str(port), "--config", str(path)])
        self.assertEqual(rc, 2)
        self.assertIn("port %d is already in use (another relay running?)" % port, err.getvalue())

    def test_serve_port_errors_are_told_apart(self):
        import contextlib
        import io
        path = Path(self.tmp.name) / "p.json"
        path.write_text(json.dumps({"mac": MAC, "secret": SECRET}))
        for code, text in ((10013, "reserved by Windows or not allowed (try another, e.g. 8765)"),
                           (10048, "already in use (another relay running?)")):
            def boom(*a, code=code):
                e = OSError(code, "fake")
                e.winerror = code
                raise e
            err = io.StringIO()
            with mock_patch(relay, "make_server", boom), contextlib.redirect_stderr(err):
                rc = relay.main(["serve", "--bind", "127.0.0.1", "--port", "8123", "--config", str(path)])
            self.assertEqual(rc, 2)
            self.assertIn("port 8123 is " + text, err.getvalue())

    def test_log_path_next_to_config(self):
        p = Path(self.tmp.name) / "alt" / "relay.json"
        self.assertEqual(relay.log_path(p), p.parent / "wake.log")

    def test_connection_cap_closes_extra_connections(self):
        srv = relay.make_server(self.relay, "127.0.0.1", 0, max_connections=2, admit_wait=0.3)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        socks = []
        try:
            port = srv.server_address[1]
            for _ in range(2):   # two idle connections hold both slots
                c = socket.create_connection(("127.0.0.1", port), timeout=3)
                socks.append(c)
            extra = socket.create_connection(("127.0.0.1", port), timeout=3)
            socks.append(extra)
            self.assertEqual(extra.recv(10), b"")   # closed by the server at once
            socks[0].close()   # a slot frees up: the next client is served
            for _ in range(100):
                c = socket.create_connection(("127.0.0.1", port), timeout=3)
                socks.append(c)
                c.sendall(b"GET /nope HTTP/1.0\r\n\r\n")
                if c.recv(20).startswith(b"HTTP/"):
                    break
            else:
                self.fail("no connection was served after a slot freed up")
        finally:
            srv.shutdown()
            srv.server_close()
            for c in socks:
                c.close()
            t.join(5)

    def start(self, **kw):
        srv = relay.make_server(self.relay, "127.0.0.1", 0, **kw)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()

        def stop():
            srv.shutdown()
            srv.server_close()
            t.join(5)
        self.addCleanup(stop)
        return srv.server_address[1]

    def test_per_ip_cap_closes_the_fifth_connection_of_one_client(self):
        self.assertEqual((relay.MAX_PER_IP, relay.MAX_CONNECTIONS), (12, 32))
        port = self.start(per_ip=2, admit_wait=0.3)
        held = [socket.create_connection(("127.0.0.1", port), timeout=3) for _ in range(2)]
        self.addCleanup(lambda: [c.close() for c in held])
        extra = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.addCleanup(extra.close)
        self.assertEqual(extra.recv(10), b"")   # same address, over its cap: closed at once
        held[0].close()
        for _ in range(100):   # its slot frees up again
            c = socket.create_connection(("127.0.0.1", port), timeout=3)
            self.addCleanup(c.close)
            c.sendall(b"GET /nope HTTP/1.0\r\n\r\n")
            if c.recv(20).startswith(b"HTTP/"):
                break
        else:
            self.fail("not served after a slot freed up")

    def test_eight_parallel_gets_from_one_client_all_succeed(self):
        port = self.start()
        out = []

        def get():
            c = socket.create_connection(("127.0.0.1", port), timeout=5)
            try:
                c.sendall(b"GET /nope HTTP/1.0\r\n\r\n")
                out.append(c.recv(20).startswith(b"HTTP/"))
            finally:
                c.close()
        ts = [threading.Thread(target=get) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        self.assertEqual(out, [True] * 8)

    def test_extra_connection_waits_for_a_slot(self):
        port = self.start(per_ip=1, admit_wait=3.0)
        first = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.addCleanup(first.close)
        second = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.addCleanup(second.close)
        second.sendall(b"GET /nope HTTP/1.0\r\n\r\n")
        threading.Timer(0.3, first.close).start()   # frees the slot while the second one waits
        self.assertTrue(second.recv(20).startswith(b"HTTP/"))

    def test_slow_client_is_cut_off_by_the_overall_deadline_and_blocks_nobody(self):
        import time
        port = self.start(per_ip=2, deadline=1.0)
        try:   # a second client address; 127.0.0.2 is loopback too on Windows and Linux
            other = socket.socket()
            other.bind(("127.0.0.2", 0))
            other.close()
        except OSError:
            self.skipTest("127.0.0.2 cannot be used as a source address here")
        slow = [socket.create_connection(("127.0.0.1", port), timeout=5) for _ in range(2)]   # fills its cap
        self.addCleanup(lambda: [c.close() for c in slow])
        t0 = time.time()
        # a client from another address still gets its wake while the slow one hangs about
        c = socket.socket()
        c.settimeout(5)
        c.bind(("127.0.0.2", 0))
        c.connect(("127.0.0.1", port))
        self.addCleanup(c.close)
        h = sign_headers("POST", "/api/wake", b"", ts=int(self.now))
        req = "POST /api/wake HTTP/1.0\r\nContent-Length: 0\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items())
        c.sendall((req + "\r\n").encode())
        self.assertTrue(c.recv(50).startswith(b"HTTP/1.0 200"))
        self.assertEqual(self.udp.recv(200)[6:12], bytes.fromhex(MAC.replace(":", "")))
        # the slow client dribbles a byte at a time (every read is quick, so no per-read timeout would fire)
        slow[0].sendall(b"G")
        slow[0].settimeout(5)
        end = None
        while time.time() - t0 < 4:
            try:
                slow[0].sendall(b"E")
                time.sleep(0.2)
            except OSError:
                end = time.time() - t0
                break
        if end is None:
            try:
                end = time.time() - t0 if slow[0].recv(10) == b"" else None
            except OSError:
                end = time.time() - t0
        self.assertIsNotNone(end, "the slow connection was not closed")
        self.assertLess(end, 3.5)   # deadline 1 s, not the 5 s read timeout

    def test_read_timeout_is_short(self):
        self.assertEqual(relay.REQUEST_TIMEOUT, 5)
        self.assertEqual(relay.MAX_CONNECTIONS, 32)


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

    def test_explicit_bind_only_tailscale_or_loopback(self):
        def no_ts():
            return None
        for ok in ("100.64.0.1", "100.101.102.103", "100.127.255.254", "127.0.0.1"):
            self.assertEqual(relay.resolve_bind(ok, False, tailscale=no_ts), ok)
        for bad in ("0", "", "0.0.0.0", "192.168.1.5", "10.0.0.2", "100.128.0.1", "100.63.255.255",
                    "localhost", "example.com", "8.8.8.8"):
            if not bad:
                continue
            with self.assertRaises(relay.BindError, msg=bad) as cm:
                relay.resolve_bind(bad, False, tailscale=no_ts)
            self.assertIn("--lan", str(cm.exception))

    def test_ipv6_bind_is_refused_with_a_clear_message(self):
        for lan in (False, True):
            for v6 in ("::1", "::", "fe80::1"):
                with self.assertRaises(relay.BindError, msg=v6) as cm:
                    relay.resolve_bind(v6, lan, tailscale=lambda: None)
                self.assertIn("IPv4 only", str(cm.exception))

    def test_lan_allows_explicit_lan_address(self):
        self.assertEqual(relay.resolve_bind("192.168.1.5", True, tailscale=lambda: None), "192.168.1.5")


class TailscaleDetection(unittest.TestCase):
    class FakeSock:
        def __init__(self, ip, fail=False):
            self.ip, self.fail, self.connected = ip, fail, None

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def connect(self, addr):
            if self.fail:
                raise OSError("Network is unreachable")
            self.connected = addr

        def getsockname(self):
            return (self.ip, 54321)

    @staticmethod
    def probe_ok(log):
        class Conn:
            def close(self):
                pass

        def probe(addr, timeout=None):
            log.append((addr, timeout))
            return Conn()
        return probe

    def factory(self, ip, fail=False):
        made = []

        def make(*a, **k):
            s = self.FakeSock(ip, fail)
            made.append(s)
            return s
        make.made = made
        return make

    def test_socket_fallback_uses_the_tailscale_dns_address(self):
        f = self.factory("100.101.102.103")
        probes = []
        self.assertEqual(relay._tailscale_from_socket(f, self.probe_ok(probes)), "100.101.102.103")
        self.assertEqual(f.made[0].connected, ("100.100.100.100", 53))
        self.assertEqual(probes, [(("100.100.100.100", 53), 1.0)])   # TCP probe, 1 s

    def test_socket_fallback_rejects_non_tailscale_and_errors(self):
        probes = []
        self.assertIsNone(relay._tailscale_from_socket(self.factory("192.168.1.9"), self.probe_ok(probes)))
        self.assertIsNone(relay._tailscale_from_socket(self.factory("0.0.0.0"), self.probe_ok(probes)))
        self.assertIsNone(relay._tailscale_from_socket(self.factory("x", fail=True), self.probe_ok(probes)))
        self.assertEqual(probes, [])

    def test_carrier_cgnat_address_is_not_taken_without_the_tailnet_resolver(self):
        def refused(addr, timeout=None):
            raise OSError("timed out")
        # 100.64/10 source address (carrier CGNAT) but 100.100.100.100:53 does not answer: no detection
        self.assertIsNone(relay._tailscale_from_socket(self.factory("100.88.1.2"), refused))
        with self.assertRaises(relay.BindError) as cm:
            relay.resolve_bind(None, False, tailscale=lambda: relay._tailscale_from_socket(
                self.factory("100.88.1.2"), refused))
        self.assertIn("--bind", str(cm.exception))

    def test_cli_missing_falls_back_to_socket(self):
        from unittest import mock
        with mock.patch.object(relay.subprocess, "run", side_effect=FileNotFoundError("tailscale")), \
                mock.patch.object(relay, "_tailscale_from_socket", return_value="100.80.1.2"):
            self.assertEqual(relay.tailscale_ipv4(), "100.80.1.2")

    def test_cli_answer_wins_and_must_be_in_range(self):
        from unittest import mock

        def run(argv, **k):
            return mock.Mock(returncode=0, stdout="192.168.1.5\n")
        with mock.patch.object(relay.subprocess, "run", run), \
                mock.patch.object(relay, "_tailscale_from_socket", return_value=None):
            self.assertIsNone(relay.tailscale_ipv4())
        with mock.patch.object(relay.subprocess, "run", lambda argv, **k: mock.Mock(returncode=0, stdout="100.64.0.7\n")):
            self.assertEqual(relay.tailscale_ipv4(), "100.64.0.7")

    def test_pairing_uses_detected_address_and_placeholder_only_without(self):
        import io
        from unittest import mock
        cfg = {"mac": MAC, "secret": SECRET, "public_host": ""}
        out = io.StringIO()
        with mock.patch.object(relay, "tailscale_ipv4", return_value="100.80.1.2"):
            relay.print_pairing(cfg, out=out)
        self.assertIn(f"http://100.80.1.2:8765/#pair={SECRET}", out.getvalue())
        self.assertNotIn("<tailscale-ip", out.getvalue())
        text = out.getvalue()
        self.assertLess(text.index("autopilot Android app"), text.index("phone browser"))
        links = relay.pairing_links("100.80.1.2", 8765, SECRET)
        from vobank_wake import qr
        encoded = []
        with mock.patch.object(relay, "tailscale_ipv4", return_value="100.80.1.2"),                 mock.patch.object(qr, "print_qr", lambda link, o=None: encoded.append(link)):
            relay.print_pairing(cfg, out=io.StringIO())
        self.assertEqual(encoded, [links["app"], links["web"]])
        qr.encode(links["app"])   # fits the supported QR versions
        out = io.StringIO()
        with mock.patch.object(relay, "tailscale_ipv4", return_value=None):
            relay.print_pairing(cfg, out=out)
        self.assertIn("<tailscale-ip-of-this-device>", out.getvalue())
        self.assertIn("Tailscale address was not found", out.getvalue())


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


class WebPage(unittest.TestCase):
    def test_relay_starting_text_in_all_languages(self):
        import re
        text = (Path(relay.WEB_DIR) / "app.js").read_text(encoding="utf-8")
        table = text.split("const T = {", 1)[1].split("\n};", 1)[0]
        blocks = re.split(r"\n  '?([A-Za-z-]+)'?: \{", "\n" + table)
        langs = dict(zip(blocks[1::2], blocks[2::2]))
        self.assertEqual(sorted(langs), sorted(["en", "ru", "de", "es", "fr", "it", "ja", "ko", "pl", "pt-BR", "tr", "uk",
                                                "zh-CN"]))
        for lang, body in langs.items():
            m = re.search(r"starting: '([^']{10,})'", body)
            self.assertIsNotNone(m, lang)
        self.assertEqual(len({re.search(r"starting: '([^']+)'", b).group(1) for b in langs.values()}), 13)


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


class Round7(unittest.TestCase):
    """Review round 7: one address cannot fill the shared waiting queue; ports outside 1-65535 are refused."""

    def test_waiting_is_capped_per_address(self):
        from vobank_wake import relay as R
        self.assertLessEqual(R.MAX_WAITING_PER_IP, R.MAX_WAITING // 4)
        with open(R.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("self._wait_ip.get(ip, 0) >= MAX_WAITING_PER_IP", src)

    def test_port_range(self):
        import argparse
        from vobank_wake import relay as R
        self.assertEqual(R._port("8765"), 8765)
        for bad in ("0", "70000", "x"):
            with self.assertRaises(argparse.ArgumentTypeError):
                R._port(bad)


class Round8(ServerCase):
    """Review round 8: secret rotation without restart, waiting for Tailscale, init keeps the port."""

    def write_cfg(self, path, secret, bump):
        path.write_text(json.dumps({"secret": secret, "mac": MAC}), encoding="utf-8")
        st = path.stat()
        os.utime(str(path), ns=(st.st_atime_ns, st.st_mtime_ns + bump))

    def test_rotated_secret_is_picked_up_and_bad_file_fails_closed(self):
        path = Path(self.tmp.name) / "relay.json"
        self.write_cfg(path, SECRET, 0)
        self.relay.config_file = path
        self.relay._cfg_stat = self.relay._stat_key()
        self.assertEqual(self.call("GET", "/api/status")[0], 200)
        new = "n3w-" + "z" * 40
        self.write_cfg(path, new, 1_000_000)
        self.assertEqual(self.call("GET", "/api/status")[0], 401)                  # old signature
        self.assertEqual(self.call("GET", "/api/status", secret=new)[0], 503)     # just started with the new secret
        self.now += 20
        self.assertEqual(self.call("GET", "/api/status", secret=new)[0], 200)      # new signature
        path.write_text("{ not json", encoding="utf-8")
        os.utime(str(path), ns=(0, 5_000_000_000))
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):   # the reload failure is reported once on stderr
            self.assertEqual(self.call("GET", "/api/status", secret=new)[0], 401)  # fail closed, not the old secret
        self.assertEqual(self.call("GET", "/api/status")[0], 401)
        self.write_cfg(path, new, 9_000_000_000)
        self.call("GET", "/api/status", secret=new)   # reload
        self.now += 20
        self.assertEqual(self.call("GET", "/api/status", secret=new)[0], 200)

    def test_wait_for_tailscale_retries_then_gives_up(self):
        t = [0.0]
        calls = []

        def ts():
            calls.append(t[0])
            return "100.64.0.7" if len(calls) >= 3 else None

        def sleep(s):
            t[0] += s
        def mono():
            return t[0]
        self.assertEqual(relay.resolve_wait_bind(None, False, 60, ts, sleep, mono), "100.64.0.7")
        self.assertEqual(calls, [0.0, 5.0, 10.0])
        with self.assertRaises(relay.BindError):
            relay.resolve_wait_bind(None, False, 12, lambda: None, sleep, mono)
        with self.assertRaises(relay.BindError):                                   # default 0: no waiting
            relay.resolve_wait_bind(None, False, 0, lambda: None, sleep, mono)

    def test_init_keeps_existing_port(self):
        import contextlib
        import io
        path = Path(self.tmp.name) / "i.json"
        base = ["init", "--mac", MAC, "--host", "100.64.0.5", "--config", str(path)]
        with contextlib.redirect_stdout(io.StringIO()):
            relay.main(base + ["--port", "9000"])
            relay.main(base)
            self.assertEqual(json.loads(path.read_text())["port"], 9000)
            relay.main(base + ["--port", "9100"])
            self.assertEqual(json.loads(path.read_text())["port"], 9100)
            path.unlink()
            relay.main(base)
        self.assertEqual(json.loads(path.read_text())["port"], relay.DEFAULT_PORT)


class Round9(ServerCase):
    """Review round 9: relay rotate, init --force keeps fields, reload keeps nonces for the same secret."""

    write_cfg = Round8.write_cfg

    def _run(self, *argv):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = relay.main(list(argv))
        return rc, buf.getvalue()

    def _full(self, path):
        path.write_text(json.dumps({"secret": SECRET, "mac": MAC, "port": 9123, "pc_host": "pc1", "broadcast": "10.0.0.255",
                                    "public_host": "100.64.0.9", "rdp_port": 3390}), encoding="utf-8")

    def test_rotate_keeps_fields_and_running_relay_switches(self):
        path = Path(self.tmp.name) / "r.json"
        self._full(path)
        before = json.loads(path.read_text())
        self.relay.config_file = path
        self.relay._cfg_stat = self.relay._stat_key()
        self.assertEqual(self.call("GET", "/api/status")[0], 200)
        rc, out = self._run("rotate", "--config", str(path))
        self.assertEqual(rc, 0)
        after = json.loads(path.read_text())
        self.assertNotEqual(after["secret"], SECRET)
        self.assertEqual({k: v for k, v in after.items() if k != "secret"},
                         {k: v for k, v in before.items() if k != "secret"})
        self.assertIn(after["secret"], out)
        self.assertEqual([p for p in os.listdir(self.tmp.name) if p.endswith(".tmp")], [])
        self.assertEqual(self.call("GET", "/api/status")[0], 401)
        self.now += 20   # the just-started window after the secret changed
        self.assertEqual(self.call("GET", "/api/status", secret=after["secret"])[0], 200)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_load_config_validates_fields(self):
        path = Path(self.tmp.name) / "v.json"
        for k, bad in (("rdp_port", "x"), ("rdp_port", 0), ("rdp_port", 70000), ("rdp_port", True), ("mac", 5),
                       ("pc_host", 5), ("broadcast", []), ("public_host", 1), ("port", "abc")):
            self._full(path)
            d = json.loads(path.read_text())
            d[k] = bad
            path.write_text(json.dumps(d), encoding="utf-8")
            with self.assertRaises(SystemExit) as cm:
                relay.load_config(path)
            self.assertIn("not usable", str(cm.exception.code), (k, bad))
        path.write_text("[1]", encoding="utf-8")
        with self.assertRaises(SystemExit):
            relay.load_config(path)

    def test_reload_failure_logged_once_per_change(self):
        import contextlib
        import io
        path = Path(self.tmp.name) / "l.json"
        self._full(path)
        self.relay.config_file = path
        self.relay._cfg_stat = self.relay._stat_key()
        path.write_text(json.dumps(dict(json.loads(path.read_text()), rdp_port="x")), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for _ in range(3):
                self.assertEqual(self.call("GET", "/api/status")[0], 401)
        self.assertEqual(err.getvalue().count("config reload failed:"), 1)
        self.assertIn("refusing requests until it is fixed", err.getvalue())
        self.assertEqual((Path(self.tmp.name) / "wake.log").read_text().count("config reload failed:"), 1)

    def test_rotate_clears_wake_history(self):
        path = Path(self.tmp.name) / "w.json"
        self._full(path)
        self.relay.config_file = path
        self.relay._cfg_stat = self.relay._stat_key()
        for _ in range(relay.WAKE_LIMIT):
            self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 200)
        self.assertEqual(self.call("POST", "/api/wake", b"{}")[0], 429)
        rc, _ = self._run("rotate", "--config", str(path))
        self.assertEqual(rc, 0)
        new = json.loads(path.read_text())["secret"]
        self.assertEqual(self.call("GET", "/api/status")[0], 401)   # the reload happens here
        self.now += 20
        self.assertEqual(self.call("POST", "/api/wake", b"{}", secret=new)[0], 200)

    def test_bad_port_in_config_is_a_clean_error(self):
        for bad in ("abc", 0, 70000):
            path = Path(self.tmp.name) / "p.json"
            self._full(path)
            cfg = json.loads(path.read_text())
            cfg["port"] = bad
            path.write_text(json.dumps(cfg), encoding="utf-8")
            for cmd in ("serve", "status", "rotate"):
                with self.assertRaises(SystemExit) as cm:
                    self._run(cmd, "--config", str(path))
                self.assertIn("port", str(cm.exception))
            rc, _ = self._run("init", "--config", str(path))   # round 16: init repairs it (default port), exit 0
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(path.read_text())["port"], relay.DEFAULT_PORT)

    def test_status_prints_no_bind_field(self):
        path = Path(self.tmp.name) / "b.json"
        self._full(path)
        _, out = self._run("status", "--config", str(path))
        self.assertNotIn("Bind:", out)
        self.assertIn("9123", out)

    def test_rotate_without_config_fails(self):
        with self.assertRaises(SystemExit):
            self._run("rotate", "--config", str(Path(self.tmp.name) / "none.json"))

    def test_init_force_without_mac_keeps_fields(self):
        path = Path(self.tmp.name) / "f.json"
        self._full(path)
        before = json.loads(path.read_text())
        rc, _ = self._run("init", "--force", "--config", str(path))
        self.assertEqual(rc, 0)
        after = json.loads(path.read_text())
        self.assertNotEqual(after["secret"], SECRET)
        self.assertEqual({k: v for k, v in after.items() if k != "secret"},
                         {k: v for k, v in before.items() if k != "secret"})
        rc, _ = self._run("init", "--config", str(Path(self.tmp.name) / "new.json"))
        self.assertEqual(rc, 2)   # no config yet: --mac required

    def test_reload_with_same_secret_keeps_nonces(self):
        path = Path(self.tmp.name) / "s.json"
        self.write_cfg(path, SECRET, 0)
        self.relay.config_file = path
        self.relay._cfg_stat = self.relay._stat_key()
        st, _, _, h = self.call("GET", "/api/status")
        self.assertEqual(st, 200)
        self.assertEqual(self.call("GET", "/api/status", signed=False, headers=h)[0], 401)
        self.write_cfg(path, SECRET, 1_000_000)
        self.assertEqual(self.call("GET", "/api/status", signed=False, headers=h)[0], 401)


class Round13(unittest.TestCase):
    def test_child_environment_is_an_allowlist(self):
        from unittest import mock
        from vobank_wake import winpaths as W
        planted = {"COR_ENABLE_PROFILING": "1", "COR_PROFILER_PATH": r"C:\evil.dll", "DOTNET_STARTUP_HOOKS": "x",
                   "PSModulePath": r"C:\Users\u\Documents\WindowsPowerShell\Modules", "PATH": r"C:\Users\u\bin",
                   "USERNAME": "u"}
        with mock.patch.dict(os.environ, planted, clear=False), \
                mock.patch.object(W, "system32", return_value=r"C:\Windows\System32"), \
                mock.patch.object(W, "program_files", return_value=r"C:\Program Files"), \
                mock.patch.object(W, "program_files_x86", return_value=r"C:\Program Files (x86)"):
            env = W.clean_env()
        for k in ("COR_ENABLE_PROFILING", "COR_PROFILER_PATH", "DOTNET_STARTUP_HOOKS"):
            self.assertNotIn(k, env)
        self.assertEqual(env["PSModulePath"], os.path.join(r"C:\Windows\System32", "WindowsPowerShell", "v1.0", "Modules"))
        self.assertNotIn(r"C:\Users\u\bin", env["PATH"])
        self.assertEqual(env["USERNAME"], "u")


class Round15(unittest.TestCase):
    def test_hand_edited_string_rdp_port_still_works(self):
        import tempfile
        from vobank_wake import relay as R
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text(json.dumps({"mac": "04:7c:16:5a:9e:2e", "secret": "s" * 40, "rdp_port": "3390"}), encoding="utf-8")
            self.assertEqual(R.load_config(p)["rdp_port"], 3390)
            p.write_text(json.dumps({"mac": "04:7c:16:5a:9e:2e", "secret": "s" * 40, "rdp_port": "x"}), encoding="utf-8")
            with self.assertRaises(SystemExit) as cm:
                R.load_config(p)
            self.assertIn("field rdp_port", str(cm.exception.code))
            self.assertNotIn("--force", str(cm.exception.code))
