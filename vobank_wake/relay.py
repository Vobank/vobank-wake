"""The relay: a small always-on helper at home that sends the Wake-on-LAN packet when the phone asks.

Runs on Linux, Termux, macOS or Windows with the standard library only. It binds to the Tailscale address
(never to the open internet), serves a one-button web page, and answers two signed API calls:

    GET  /api/status -> {"pc": "up"|"down", "since": <unix time>, ...}   (TCP connect to the PC's RDP port)
    POST /api/wake   -> {"sent": true}  (3 magic packets, 1 s apart; the first goes out before the reply,
                        a failed first send answers 502 {"sent": false, "error": ...})

Request signing is exactly autopilot-remote's scheme (autopilot_remote.py in claude-code-autopilot, `Remote.verify`,
`signature_h`, `reply_signature`; client side web/sign.js, copied into web/): headers X-AR-Time, X-AR-Nonce,
X-AR-Sig (+ X-AR-Body for POST) with
    X-AR-Sig = HMAC-SHA256(secret, METHOD \\n PATH \\n TIME \\n NONCE \\n SHA256(BODY))
and replies to /api/ carry X-AR-Reply-Sig = HMAC-SHA256(secret, "reply\\n" NONCE "\\n" STATUS "\\n" SHA256(BODY)).
Old or future timestamps and repeated nonces are rejected. The secret is the base64url string itself (UTF-8 bytes
are the HMAC key), as autopilot-remote uses its pairing token.

Pairing link (analogous to autopilot-remote's): web `http://<host>:<port>/#pair=<secret>` (the secret stays in the
URL fragment, never sent over the network) and app `vobank-wake://pair?url=<origin>&token=<secret>`.

The relay never runs commands from requests and never starts a shell.
"""

import argparse
import errno
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections import OrderedDict, deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Optional
from urllib.parse import quote, urlparse

from . import __version__, magic, winpaths

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 8765
RDP_PORT = 3389
SIG_WINDOW = 120        # seconds a signed request stays valid
FUTURE_SKEW = 10        # seconds a request may be dated ahead of the relay's clock
NONCE_KEEP = 600        # nonces are remembered 10 minutes
MAX_BODY = 1024         # bytes; the relay's API takes no real body
WAKE_LIMIT = 6          # wakes ...
WAKE_WINDOW = 600       # ... per 10 minutes
STATUS_CACHE = 3.0      # seconds
STATUS_TIMEOUT = 1.5    # seconds for the TCP connect
REQUEST_TIMEOUT = 5      # seconds a client may take to send its request (slowloris)
MAX_CONNECTIONS = 32    # simultaneous connections; further ones wait ADMIT_WAIT seconds, then are closed
MAX_PER_IP = 12         # simultaneous connections from one client address (a browser opens several)
ADMIT_WAIT = 2.0        # seconds an extra connection waits for a free slot
MAX_WAITING = 64        # connections waiting for a slot at once; more are closed at once
MAX_WAITING_PER_IP = 4  # of those, from one client address


def _port(text: str) -> int:
    """argparse type: a TCP port 1-65535."""
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number: %r" % text)
    if not 1 <= n <= 65535:
        raise argparse.ArgumentTypeError("port must be 1-65535, got %d" % n)
    return n
CONNECTION_DEADLINE = 10.0   # seconds a connection may live in total (not per read): a slow client is cut off
TAILSCALE_DNS = ("100.100.100.100", 53)   # answers only inside the tailnet
PROBE_TIMEOUT = 1.0
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
EMPTY_SHA = hashlib.sha256(b"").hexdigest()

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/sign.js": ("sign.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST",
    "Access-Control-Allow-Headers": "Content-Type, X-AR-Time, X-AR-Nonce, X-AR-Sig, X-AR-Body",
    "Access-Control-Expose-Headers": "X-AR-Reply-Sig",
    "Access-Control-Max-Age": "600",
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


# ------------------------------------------------------------------------------------------- paths / config
def cfg_port(cfg: Dict[str, Any]) -> int:
    """The config's port (default DEFAULT_PORT); ValueError when it is not a number from 1 to 65535."""
    v = cfg.get("port")
    if v is None or v == "":
        return DEFAULT_PORT
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise ValueError("port must be a number from 1 to 65535, got %r" % (v,))
    try:
        n = int(v)
    except ValueError:
        raise ValueError("port must be a number from 1 to 65535, got %r" % (v,))
    if not 1 <= n <= 65535:
        raise ValueError("port must be a number from 1 to 65535, got %r" % (v,))
    return n


def config_path() -> Path:
    """``~/.config/vobank-wake/relay.json`` (the same place on every OS)."""
    return Path.home() / ".config" / "vobank-wake" / "relay.json"


def log_path(config: Optional[Path] = None) -> Path:
    """``~/.local/state/vobank-wake/wake.log``; with an explicit config file, ``wake.log`` next to that file."""
    if config is not None:
        return Path(config).parent / "wake.log"
    return Path.home() / ".local" / "state" / "vobank-wake" / "wake.log"


def write_private(path: Path, text: str) -> None:
    """Write `text` to `path`, creating it with mode 0600 on POSIX (Windows ACLs already default to the user)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".%d.tmp" % os.getpid())   # atomic: a reader never sees a half-written file
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        if os.name == "posix":
            os.chmod(str(tmp), 0o600)
        os.replace(str(tmp), str(path))
    except BaseException:
        try:
            os.unlink(str(tmp))
        except OSError:
            pass
        raise


def _port_ok(v: Any) -> bool:
    """A port number (int or digit string) from 1 to 65535."""
    return not isinstance(v, bool) and isinstance(v, (int, str)) \
        and re.fullmatch(r"\d{1,5}", str(v).strip(), re.ASCII) is not None and 1 <= int(v) <= 65535


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Read the relay config; raises SystemExit with a clear message if it is missing or unusable."""
    p = path or config_path()
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("the file must hold a JSON object")
        if not isinstance(cfg["mac"], str):
            raise ValueError("mac must be a string")
        magic.parse_mac(cfg["mac"])
        if not isinstance(cfg["secret"], str) or len(cfg["secret"]) < 32:
            raise ValueError("secret too short")
        if "port" in cfg:
            cfg_port(cfg)
        rp = cfg.get("rdp_port")
        if rp is not None:
            if not _port_ok(rp):
                raise ValueError("field rdp_port must be a number from 1 to 65535, got %r" % (rp,))
            cfg["rdp_port"] = int(rp)   # "3390" (hand-edited) works as before
        for k in ("pc_host", "broadcast", "public_host"):
            if cfg.get(k) is not None and not isinstance(cfg[k], str):
                raise ValueError("field %s must be a string, got %r" % (k, cfg[k]))
    except FileNotFoundError:
        raise SystemExit(f"no relay config at {p}: run `python -m vobank_wake relay init --mac <PC MAC>` first")
    except KeyError as e:
        raise SystemExit(f"relay config {p} is not usable (missing field {e}): add it, or run "
                         "`relay init --mac <PC MAC>` (a new secret: the phone must be paired again)")
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise SystemExit(f"relay config {p} is not usable ({e}): correct that field in the file, or run "
                         "`relay init` (it drops an unusable optional field and keeps the secret)")
    return cfg


# ------------------------------------------------------------------------------------------- signing
def signature_h(secret: str, method: str, path: str, ts: str, nonce: str, body_sha: str) -> str:
    """Request signature (same as autopilot-remote's `signature_h`)."""
    canonical = "\n".join([method.upper(), path, ts, nonce, body_sha])
    return hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def reply_signature(secret: str, nonce: str, status: int, body: bytes) -> str:
    """Reply signature (same as autopilot-remote's `reply_signature`)."""
    msg = f"reply\n{nonce}\n{int(status)}\n{hashlib.sha256(body).hexdigest()}"
    return hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()


# ------------------------------------------------------------------------------------------- relay state
class WakeError(Exception):
    """The wake packet could not be sent."""


class Relay:
    """Everything the HTTP handler needs: secret, target PC, nonce memory, rate limit, status cache, wake log.

    `wake_fn(mac, broadcast)` and `status_fn(host, port)` are injectable so tests need no real LAN; `clock`
    likewise. `started` is the time before which signed requests are refused (nonces are kept in memory only, so
    a request signed before a restart could be a replay).
    """

    def __init__(self, cfg: Dict[str, Any], wake_fn: Optional[Callable[[bytes, str], None]] = None,
                 status_fn: Optional[Callable[[str, int], bool]] = None, clock: Callable[[], float] = time.time,
                 wake_log: Optional[Path] = None, web_dir: Path = WEB_DIR, started: Optional[float] = None,
                 config_file: Optional[Path] = None) -> None:
        self._apply(cfg)
        # with a config file the relay re-reads it when its mtime/size change (`relay init --force` on a lost phone)
        self.config_file = config_file
        self._cfg_stat = self._stat_key() if config_file else None
        self.wake_fn = wake_fn or self._default_wake
        self.status_fn = status_fn or self._tcp_up
        self.clock = clock
        self.wake_log = wake_log if wake_log is not None else log_path()
        self.web_dir = web_dir
        self.started = clock() if started is None else started
        self.lock = threading.Lock()
        self.nonces: "OrderedDict[str, float]" = OrderedDict()
        self.wakes: Deque[float] = deque()
        self._status: Optional[Dict[str, Any]] = None
        self._status_at = 0.0

    def _apply(self, cfg: Dict[str, Any]) -> None:
        self.secret: Optional[str] = cfg["secret"]
        self.mac = magic.parse_mac(cfg["mac"])
        self.pc_host: str = cfg.get("pc_host") or ""
        self.broadcast: str = cfg.get("broadcast") or magic.DEFAULT_BROADCAST
        self.rdp_port: int = int(cfg.get("rdp_port") or RDP_PORT)

    def _stat_key(self) -> Optional[tuple]:
        try:
            st = os.stat(str(self.config_file))
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def refresh(self) -> None:
        """Cheap per-request check: when the config file's mtime/size differ from what was loaded, load it again.
        An unusable or missing file leaves NO secret (every request is refused: fail closed), never the old one."""
        if self.config_file is None:
            return
        key = self._stat_key()
        with self.lock:
            if key == self._cfg_stat:
                return
            self._cfg_stat = key
            try:
                if key is None:
                    raise ValueError("config file missing")
                cfg = load_config(self.config_file)
                changed = cfg["secret"] != self.secret
                self._apply(cfg)
            except (SystemExit, ValueError, KeyError, TypeError) as e:
                self.secret = None
                msg = "config reload failed: %s; refusing requests until it is fixed" % (
                    e.code if isinstance(e, SystemExit) else e)
                print(msg, file=sys.stderr)   # once per change: the stat key must differ to get here again
                self._log_line(self.clock(), msg)
                return
            if changed:   # a new secret starts with a clean replay memory and the just-started window
                self.nonces.clear()
                self.wakes.clear()   # the old holder's wakes must not lock the new phone out
                self.started = self.clock()

    def _default_wake(self, mac: bytes, broadcast: str) -> None:
        """First packet now (an OSError reaches the caller, who answers 502); the other two, 1 s apart, in a thread
        so the phone gets its answer at once. Failures of the later packets are logged."""
        magic.send_magic(mac, broadcast, count=1, interval=0)

        def rest() -> None:
            time.sleep(1.0)
            try:
                magic.send_magic(mac, broadcast, count=2, interval=1.0)
            except (OSError, ValueError) as e:
                self._log_line(self.clock(), f"wake packets 2-3 failed: {e}")
        threading.Thread(target=rest, daemon=True).start()

    @staticmethod
    def _tcp_up(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=STATUS_TIMEOUT):
                return True
        except OSError:
            return False

    def verify(self, method: str, path: str, headers: Any, body_sha: str, now: float) -> Optional[str]:
        """Check the signature from the headers alone (autopilot-remote's `Remote.verify`): format, clock window,
        HMAC, then each nonce once. None = accepted, else the reason: "bad", "skew", "starting" or "replay"
        ("replay" only for a valid signature whose nonce was already used). Decided per call, no shared state."""
        ts, nonce, sig = (headers.get(h, "") or "" for h in ("X-AR-Time", "X-AR-Nonce", "X-AR-Sig"))
        secret = self.secret
        if secret is None or not (re.fullmatch(r"\d{1,12}", ts) and re.fullmatch(r"[0-9a-f]{32}", nonce)
                                  and re.fullmatch(r"[0-9a-f]{64}", sig)):
            return "bad"
        t = int(ts)
        if t < now - SIG_WINDOW or t > now + FUTURE_SKEW:
            return "skew"
        if t <= self.started + FUTURE_SKEW:
            return "starting"
        if not hmac.compare_digest(sig, signature_h(secret, method, path, ts, nonce, body_sha)):
            return "bad"
        with self.lock:
            for k in [k for k, seen in self.nonces.items() if now - seen > NONCE_KEEP]:
                del self.nonces[k]
            if nonce in self.nonces:
                return "replay"   # correctly signed, already used: a retry, not a pairing problem
            self.nonces[nonce] = now
            while len(self.nonces) > 50_000:
                self.nonces.popitem(last=False)
        return None

    def signed_while_starting(self, method: str, path: str, headers: Any, body_sha: str, now: float) -> bool:
        """A correctly signed request refused only because the relay has just (re)started: not a pairing problem
        (autopilot-remote's `signed_while_starting`). Consumes no nonce."""
        ts, nonce, sig = (headers.get(h, "") or "" for h in ("X-AR-Time", "X-AR-Nonce", "X-AR-Sig"))
        if self.secret is None or not (re.fullmatch(r"\d{1,12}", ts) and re.fullmatch(r"[0-9a-f]{32}", nonce)
                                      and re.fullmatch(r"[0-9a-f]{64}", sig)):
            return False
        t = int(ts)
        return (now - SIG_WINDOW <= t <= now + FUTURE_SKEW and t <= self.started + FUTURE_SKEW
                and hmac.compare_digest(sig, signature_h(self.secret, method, path, ts, nonce, body_sha)))

    def status(self) -> Dict[str, Any]:
        """{"pc": "up"|"down", "since": t, "pc_host": ...}; a TCP connect to PC:3389, cached for 3 s."""
        now = self.clock()
        with self.lock:
            if self._status is not None and now - self._status_at < STATUS_CACHE:
                return dict(self._status)
        up = bool(self.pc_host) and self.status_fn(self.pc_host, self.rdp_port)
        state = "up" if up else "down"
        with self.lock:
            since = self._status["since"] if self._status and self._status["pc"] == state else int(now)
            self._status = {"pc": state, "since": since, "pc_host": self.pc_host, "version": __version__}
            self._status_at = now
            return dict(self._status)

    def try_wake(self, client: str) -> Optional[int]:
        """Send the packets and log it. Returns None, or the seconds to wait when the rate limit is hit.
        Raises WakeError when the first packet could not be sent (logged; the attempt is not counted)."""
        now = self.clock()
        with self.lock:
            while self.wakes and now - self.wakes[0] > WAKE_WINDOW:
                self.wakes.popleft()
            if len(self.wakes) >= WAKE_LIMIT:
                return max(1, int(WAKE_WINDOW - (now - self.wakes[0])) + 1)
            self.wakes.append(now)
        try:
            self.wake_fn(self.mac, self.broadcast)
        except (OSError, ValueError) as e:
            with self.lock:
                if now in self.wakes:
                    self.wakes.remove(now)
            self._log_line(now, f"wake from {client} FAILED: {e}")
            raise WakeError(str(e)) from e
        self._log_wake(now, client)
        return None

    def _log_wake(self, now: float, client: str) -> None:
        self._log_line(now, f"wake from {client}")

    def _log_line(self, now: float, text: str) -> None:
        try:
            self.wake_log.parent.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
            with open(self.wake_log, "a", encoding="utf-8") as f:
                f.write(f"{stamp} {text}\n")
        except OSError:
            pass   # a full disk must not stop a wake


# ------------------------------------------------------------------------------------------- HTTP
def make_handler(relay: Relay):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"vobank-wake/{__version__}"
        sys_version = ""
        timeout = REQUEST_TIMEOUT

        def log_message(self, fmt: str, *args: Any) -> None:   # never log paths with queries or headers
            pass

        def _send(self, status: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            if self.path.startswith("/api/"):
                nonce = self.headers.get("X-AR-Nonce", "") or ""
                secret = relay.secret
                if secret and re.fullmatch(r"[0-9a-f]{32}", nonce):
                    self.send_header("X-AR-Reply-Sig", reply_signature(secret, nonce, int(status), body))
                for k, v in CORS_HEADERS.items():
                    self.send_header(k, v)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data: Any, extra: Optional[Dict[str, str]] = None) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", extra)

        def _authorized(self, body_sha: str) -> bool:
            now = relay.clock()
            relay.refresh()
            why = relay.verify(self.command, self.path, self.headers, body_sha, now)
            if why is None:
                return True
            self.close_connection = True
            if relay.signed_while_starting(self.command, self.path, self.headers, body_sha, now):
                return self._json(HTTPStatus.SERVICE_UNAVAILABLE,
                                  {"error": "the relay has just started; try again in a few seconds",
                                   "code": "just_started"}, {"Retry-After": str(FUTURE_SKEW + 1)}) or False
            nonce = self.headers.get("X-AR-Nonce", "") or ""
            if why == "replay":
                reply: Dict[str, Any] = {"error": "this request was already sent once; send it again", "code": "replay"}
            else:
                reply = {"error": "not signed with this relay's secret: pair the app again", "code": "unauthorized"}
            secret = relay.secret
            if secret and re.fullmatch(r"[0-9a-f]{32}", nonce):   # signed clock, so a phone with a wrong clock can correct itself
                reply["now"] = int(now)
                reply["now_sig"] = hmac.new(secret.encode("utf-8"), f"clock\n{nonce}\n{int(now)}".encode(),
                                            hashlib.sha256).hexdigest()
            self._json(HTTPStatus.UNAUTHORIZED, reply)
            return False

        def do_OPTIONS(self) -> None:  # noqa: N802   CORS preflight for the app
            ok = self.path.startswith("/api/")
            self._send(HTTPStatus.NO_CONTENT if ok else HTTPStatus.NOT_FOUND, b"", "text/plain")

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path in STATIC:
                return self._static(url.path)
            if url.path != "/api/status":
                return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            if not self._authorized(EMPTY_SHA):
                return
            self._json(HTTPStatus.OK, relay.status())

        def do_POST(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path != "/api/wake":
                return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            raw = (self.headers.get("Content-Length", "0") or "0").strip()
            if not re.fullmatch(r"\d{1,9}", raw):
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "bad Content-Length"})
            length = int(raw)
            if length > MAX_BODY:
                self.close_connection = True
                return self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request too large"})
            body_sha = (self.headers.get("X-AR-Body", "") or "").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", body_sha):
                body_sha = ""
            # read the (small, length-checked) body before any refusal: closing a socket with unread data makes
            # Windows send a reset, which the client sees as a network error instead of our answer
            body = self.rfile.read(length) if length else b""
            if not self._authorized(body_sha):
                return
            if len(body) != length or not hmac.compare_digest(hashlib.sha256(body).hexdigest(), body_sha):
                return self._json(HTTPStatus.BAD_REQUEST, {"error": "body does not match X-AR-Body"})
            try:
                wait = relay.try_wake(self.client_address[0])
            except WakeError as e:
                return self._json(HTTPStatus.BAD_GATEWAY, {"sent": False, "code": "send_failed",
                                                           "error": f"could not send the wake packet: {e}"})
            if wait is not None:
                return self._json(HTTPStatus.TOO_MANY_REQUESTS,
                                  {"error": "too many wakes; try again later", "code": "rate_limited",
                                   "retry_after": wait}, {"Retry-After": str(wait)})
            self._json(HTTPStatus.OK, {"sent": True})

        def _static(self, path: str) -> None:
            name, ctype = STATIC[path]
            try:
                body = (relay.web_dir / name).read_bytes()
            except OSError:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            self._send(HTTPStatus.OK, body, ctype, {"Content-Security-Policy": CSP})

    return Handler


class BoundedServer(ThreadingHTTPServer):
    """A threading server that serves at most `max_connections` connections at once and `per_ip` per client
    address; an extra connection waits up to `admit_wait` seconds for a slot, then is closed. Each connection also has an overall `deadline` (seconds,
    not per read): when it passes, the socket is shut down, so a slow client (slowloris) cannot hold a slot."""

    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second process bind a port that is already listening: never set it there.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, addr: Any, handler: Any, max_connections: int = MAX_CONNECTIONS,
                 per_ip: int = MAX_PER_IP, deadline: float = CONNECTION_DEADLINE,
                 admit_wait: float = ADMIT_WAIT) -> None:
        super().__init__(addr, handler)
        self._max = max_connections
        self._per_ip_max = per_ip
        self._deadline = deadline
        self._admit_wait = admit_wait
        self._cond = threading.Condition()
        self._total = 0
        self._waiting = 0
        self._per_ip: Dict[str, int] = {}
        self._wait_ip: Dict[str, int] = {}

    def handle_error(self, request: Any, client_address: Any) -> None:
        if isinstance(sys.exc_info()[1], OSError):
            return   # a client that vanished or was cut off by the deadline is not worth a traceback
        super().handle_error(request, client_address)

    def _admit(self, ip: str) -> bool:
        """Wait up to ``admit_wait`` seconds for a free slot (total and for this address); False when none came."""
        with self._cond:
            # waiting is limited per address too: one peer holding its slots cannot fill the queue and shut others out
            if self._waiting >= MAX_WAITING or self._wait_ip.get(ip, 0) >= MAX_WAITING_PER_IP:
                return False
            self._waiting += 1
            self._wait_ip[ip] = self._wait_ip.get(ip, 0) + 1
            try:
                ok = self._cond.wait_for(lambda: self._total < self._max and self._per_ip.get(ip, 0) < self._per_ip_max,
                                         self._admit_wait)
            finally:
                self._waiting -= 1
                w = self._wait_ip.get(ip, 0) - 1
                if w > 0:
                    self._wait_ip[ip] = w
                else:
                    self._wait_ip.pop(ip, None)
            if ok:
                self._total += 1
                self._per_ip[ip] = self._per_ip.get(ip, 0) + 1
            return ok

    def _release(self, ip: str) -> None:
        with self._cond:
            self._total -= 1
            n = self._per_ip.get(ip, 0) - 1
            if n > 0:
                self._per_ip[ip] = n
            else:
                self._per_ip.pop(ip, None)
            self._cond.notify_all()

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        ip = str(client_address[0])

        def expire() -> None:
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(self._deadline, expire)   # the deadline also covers the wait for a slot
        timer.daemon = True
        timer.start()
        try:
            if not self._admit(ip):
                self.shutdown_request(request)
                return
            try:
                super().process_request_thread(request, client_address)
            finally:
                self._release(ip)
        finally:
            timer.cancel()


def make_server(relay: Relay, bind: str, port: int, max_connections: int = MAX_CONNECTIONS,
                per_ip: int = MAX_PER_IP, deadline: float = CONNECTION_DEADLINE,
                admit_wait: float = ADMIT_WAIT) -> ThreadingHTTPServer:
    """An HTTP server for `relay` on bind:port (port 0 picks a free one). Not started."""
    return BoundedServer((bind, port), make_handler(relay), max_connections, per_ip, deadline, admit_wait)


# ------------------------------------------------------------------------------------------- binding rules
class BindError(Exception):
    """The relay refuses to start on the requested address."""


def in_tailscale_range(ip: str) -> bool:
    """True for an IPv4 address inside 100.64.0.0/10."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.version == 4 and a in TAILSCALE_NET


def _tailscale_from_cli() -> Optional[str]:
    if os.name == "nt":
        exes = (winpaths.tailscale_exe(),)   # Windows' Program Files folder only: no PATH lookup
    else:
        exes = ("tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    for exe in exes:
        try:
            out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        line = (out.stdout or "").strip().splitlines()
        if out.returncode == 0 and line and in_tailscale_range(line[0].strip()):
            return line[0].strip()
    return None


def _tailscale_from_socket(sock_factory: Callable[..., Any] = socket.socket,
                           probe: Optional[Callable[..., Any]] = None) -> Optional[str]:
    """Without the CLI (Termux/Android): connect() a UDP socket to Tailscale's DNS address 100.100.100.100, which
    sends no packet but makes the system pick the source address, and read that address back. A carrier-grade NAT
    address is also inside 100.64.0.0/10, so the address counts only when a TCP connect to 100.100.100.100:53
    succeeds within 1 s (Tailscale's own resolver answers only inside the tailnet); otherwise None."""
    try:
        with sock_factory(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(TAILSCALE_DNS)
            ip = s.getsockname()[0]
    except OSError:
        return None
    if not in_tailscale_range(ip):
        return None
    try:
        (probe or socket.create_connection)(TAILSCALE_DNS, timeout=PROBE_TIMEOUT).close()
    except OSError:
        return None
    return ip


def tailscale_ipv4() -> Optional[str]:
    """This device's Tailscale IPv4: `tailscale ip -4` (fixed argv, no shell), else the UDP-socket trick; or None."""
    return _tailscale_from_cli() or _tailscale_from_socket()


def resolve_bind(bind: Optional[str], lan: bool, tailscale: Callable[[], Optional[str]] = tailscale_ipv4) -> str:
    """Decide the address to listen on, or raise BindError.

    Without --lan only an address inside 100.64.0.0/10 (Tailscale) or a loopback address is accepted; anything
    else ("0", 0.0.0.0, ::, a LAN address, a host name) is refused. --lan allows any --bind address and, alone,
    means 0.0.0.0 (all interfaces: only for a trusted LAN). With neither, the Tailscale IPv4 is used; without
    Tailscale the relay refuses to start.
    """
    if bind:
        try:
            addr = ipaddress.ip_address(bind)
        except ValueError:
            addr = None
        if addr is not None and addr.version == 6:
            raise BindError(f"refusing to listen on {bind!r}: the relay serves IPv4 only; "
                            "use 127.0.0.1 for loopback or your Tailscale IPv4 address")
        if lan:
            return bind
        if addr is None or not ((addr.version == 4 and addr in TAILSCALE_NET) or addr.is_loopback):
            raise BindError(f"refusing to listen on {bind!r}: without --lan only a Tailscale address "
                            "(100.64.0.0/10) or a loopback address is allowed; pass --lan if you really mean "
                            "your whole local network")
        return bind
    if lan:
        return "0.0.0.0"
    ip = tailscale()
    if not ip:
        raise BindError("Tailscale address not found (`tailscale ip -4` failed and nothing answered on "
                        "100.100.100.100:53, so no address is guessed): install and sign in to Tailscale, or pass "
                        "--bind <your Tailscale IPv4 address> (or --lan for your local network, which is less safe)")
    return ip


def resolve_wait_bind(bind: Optional[str], lan: bool, wait: float = 0,
                      tailscale: Callable[[], Optional[str]] = tailscale_ipv4,
                      sleep: Callable[[float], None] = time.sleep,
                      monotonic: Callable[[], float] = time.monotonic, step: float = 5.0) -> str:
    """`resolve_bind`, but when the only problem is a missing Tailscale address, retry the detection every `step`
    seconds for up to `wait` seconds (the relay is often started at boot, before Tailscale is up). 0 = no waiting."""
    end = monotonic() + max(0.0, wait)
    while True:
        try:
            return resolve_bind(bind, lan, tailscale)
        except BindError:
            if bind or lan or monotonic() + step > end:
                raise
        sleep(step)


# ------------------------------------------------------------------------------------------- pairing
def pairing_links(host: str, port: int, secret: str) -> Dict[str, str]:
    """The web link (secret in the fragment) and the app link, for the relay at host:port."""
    origin = f"http://{host}:{port}"
    return {"web": f"{origin}/#pair={secret}",
            "app": f"vobank-wake://pair?url={quote(origin, safe='')}&token={quote(secret, safe='')}"}


def print_pairing(cfg: Dict[str, Any], out=None, path: Optional[Path] = None) -> None:
    """Print the config facts, both pairing links and a text QR of each (app first)."""
    from . import qr
    out = out or sys.stdout
    detected = cfg.get("public_host") or tailscale_ipv4()   # looked up again on every `relay status`
    host = detected or "<tailscale-ip-of-this-device>"
    links = pairing_links(host, cfg_port(cfg), cfg["secret"])
    print(f"Config:    {path or config_path()}", file=out)
    print(f"PC:        {cfg['mac']}  host {cfg.get('pc_host') or '(not set: status will show down)'}", file=out)
    print(f"Listens:   `relay serve` binds to this device's Tailscale address, port {cfg_port(cfg)}", file=out)
    print("Pairing link (keep it private; it lets whoever has it turn your PC on):", file=out)
    print(f"  {links['web']}", file=out)
    print(f"  app: {links['app']}", file=out)
    if not detected:
        print("note: this device's Tailscale address was not found, so the links above hold a placeholder. Install and "
              "sign in to Tailscale (Android: the Tailscale app), then run `relay status` again, or replace the "
              "placeholder by hand / run `relay init --host <tailscale-ip>`. No QR is drawn for a placeholder.",
              file=out)
        return
    for label, key in (("For the autopilot Android app (Turn on PC button)", "app"), ("For a phone browser", "web")):
        print(f"{label}:", file=out)
        try:
            qr.print_qr(links[key], out)
        except ValueError as e:
            print(f"(no QR: {e})", file=out)


# ------------------------------------------------------------------------------------------- CLI
def _read_old(path: Path) -> Dict[str, Any]:
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return old if isinstance(old, dict) else {}


def _good_secret(old: Dict[str, Any]) -> bool:
    return isinstance(old.get("secret"), str) and len(old["secret"]) >= 32


def _cmd_init(args: argparse.Namespace) -> int:
    path = Path(args.config) if args.config else config_path()
    old = _read_old(path) if path.exists() else {}
    try:
        if not (args.mac or old.get("mac")):
            raise ValueError("--mac is required when there is no config yet")
        mac = magic.format_mac(magic.parse_mac(args.mac or old["mac"]))
    except (ValueError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        old_port = cfg_port(old)
    except ValueError as e:
        if not args.port:
            print(f"note: the existing config's port is unusable ({e}); using {DEFAULT_PORT} (or pass --port)",
                  file=sys.stderr)
        old_port = DEFAULT_PORT
    keep = _good_secret(old) and not args.force
    secret = old["secret"] if keep else secrets.token_urlsafe(32)
    host = args.host or (old.get("public_host") if isinstance(old.get("public_host"), str) else None) or tailscale_ipv4()
    cfg = dict(old)   # every field not given on the command line stays (rdp_port, bind, ...)
    # init always leaves a usable file: an unusable optional field kept from the old file is dropped (its default
    # applies) unless the command line gives it
    if cfg.get("rdp_port") is not None and not _port_ok(cfg["rdp_port"]):
        print(f"note: dropped the unusable field rdp_port={cfg.pop('rdp_port')!r} (default {RDP_PORT})", file=sys.stderr)
    for k in ("pc_host", "broadcast", "public_host"):
        if cfg.get(k) is not None and not isinstance(cfg[k], str):
            print(f"note: dropped the unusable field {k}={cfg.pop(k)!r}", file=sys.stderr)
    cfg.update({"mac": mac, "secret": secret, "pc_host": args.pc_host or cfg.get("pc_host") or "",
                "broadcast": args.broadcast or cfg.get("broadcast") or magic.DEFAULT_BROADCAST,
                "port": args.port or old_port, "public_host": host or ""})
    write_private(path, json.dumps(cfg, indent=2) + "\n")
    print(f"Wrote {path}" + (" (existing secret kept; use --force for a new one)" if keep else ""))
    print_pairing(cfg, path=path)
    return 0


def _cmd_rotate(args: argparse.Namespace) -> int:
    """Lost phone: replace ONLY the secret; the running relay picks it up on the next request."""
    path = Path(args.config) if args.config else config_path()
    cfg = load_config(path)
    cfg = dict(_read_old(path), secret=secrets.token_urlsafe(32))
    write_private(path, json.dumps(cfg, indent=2) + "\n")
    print(f"Rotated the secret in {path}; the old pairing no longer works.")
    print_pairing(cfg, path=path)
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    path = Path(args.config) if args.config else config_path()
    cfg = load_config(path)
    print_pairing(cfg, path=path)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    cfg_path = Path(args.config) if args.config else config_path()
    cfg = load_config(cfg_path)
    try:
        bind = resolve_wait_bind(args.bind, args.lan, args.wait_tailscale)
    except BindError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    port = args.port or cfg_port(cfg)
    relay = Relay(cfg, config_file=cfg_path, wake_log=log_path(cfg_path) if args.config else None)
    try:
        srv = make_server(relay, bind, port)
    except OSError as e:
        codes = {e.errno, getattr(e, "winerror", None)}
        if codes & {errno.EACCES, 10013}:   # WSAEACCES: reserved/excluded port range or no permission
            print(f"error: port {port} is reserved by Windows or not allowed (try another, e.g. 8765)", file=sys.stderr)
            return 2
        if codes & {errno.EADDRINUSE, 10048}:
            print(f"error: port {port} is already in use (another relay running?)", file=sys.stderr)
            return 2
        print(f"error: cannot listen on {bind}:{port}: {e}", file=sys.stderr)
        return 2
    print(f"vobank-wake relay listening on http://{bind}:{port}/ (every API request must be signed). Ctrl+C stops.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def main(argv: Optional[list] = None) -> int:
    """Entry point for ``python -m vobank_wake relay ...``."""
    ap = argparse.ArgumentParser(prog="vobank_wake relay", description="Wake-on-LAN relay for always-on devices.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="write the config with a fresh secret and print the pairing link + QR")
    p.add_argument("--mac", help="MAC address of the PC's wired network card (required when there is no config yet)")
    p.add_argument("--pc-host", help="PC's Tailscale name or IP (for the status check and the Connect button)")
    p.add_argument("--broadcast", help="broadcast address (default 255.255.255.255)")
    p.add_argument("--host", help="address the phone uses to reach this relay (default: this Tailscale IP)")
    p.add_argument("--port", type=_port, help=f"port (default: the existing config's, else {DEFAULT_PORT})")
    p.add_argument("--force", action="store_true", help="create a new secret even if a config exists")
    p.add_argument("--config", help=argparse.SUPPRESS)
    p = sub.add_parser("rotate", help="lost phone: new secret only (everything else kept), print the new pairing link + QR")
    p.add_argument("--config", help=argparse.SUPPRESS)
    p = sub.add_parser("serve", help="run the relay")
    p.add_argument("--bind", help="address to listen on (default: the Tailscale IPv4)")
    p.add_argument("--port", type=_port, help=f"port (default: config value or {DEFAULT_PORT})")
    p.add_argument("--lan", action="store_true", help="allow listening on all interfaces / a LAN address (less safe)")
    p.add_argument("--wait-tailscale", type=float, default=0, metavar="SECONDS",
                   help="if no Tailscale address is found, retry every 5 s for up to this long (default 0: exit at once)")
    p.add_argument("--config", help=argparse.SUPPRESS)
    p = sub.add_parser("status", help="show the config path, PC, listen port and the pairing link again")
    p.add_argument("--config", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    return {"init": _cmd_init, "rotate": _cmd_rotate, "serve": _cmd_serve, "status": _cmd_status}[args.cmd](args)
