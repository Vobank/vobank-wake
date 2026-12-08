"""Check-in mode: wake a sleeping PC without any always-on device at home.

The PC is put to Sleep (S3 / S0ix), not shut down.  A per-user Task Scheduler task wakes it every N minutes
(``WakeToRun``, RTC timer), runs ``checkin run``, which asks a small mailbox (ntfy.sh, or your own ntfy server)
whether the phone left the wake word there.  If yes, the PC is kept awake for a few hours; if not, the process
exits at once and Windows puts the PC back to sleep.  The topic and the wake word are the secret: whoever has them
can only wake the PC (Remote Desktop still needs Tailscale and the Windows password).

Standard library only.  Tests replace :func:`_run`, :func:`_http_get`, :func:`_http_post`,
:func:`_set_execution_state`, :func:`_sleep`, :func:`_monotonic`, :func:`_awake_clocks`, :func:`_pid_alive`, :func:`_proc_start` and :func:`data_dir` (the seams); they never create
a real task and never reach the network.
"""
from __future__ import annotations

import argparse
import email.utils
import html
import json
import os
import re
import secrets
import subprocess
import sys
import time
import http.client
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from . import winpaths

TASK_NAME = "vobank-wake-checkin"
DEFAULT_SERVER = "https://ntfy.sh"
DEFAULT_EVERY = 10
MIN_EVERY, MAX_EVERY = 5, 60
DEFAULT_STAY = 3.0
MIN_STAY, MAX_STAY = 0.5, 12.0
# when no message was handled yet the poll looks back as far as a wake may be old (2 x every + grace minutes);
# the baseline then filters what came before enable
HTTP_TIMEOUT = 10
RESPONSE_CAP = 256 * 1024        # bytes read from the mailbox; complete lines up to this are processed
DEFAULT_GRACE = 15               # minutes added to ``every``: a wake message older than that is dropped
HOLD_STEP = 5                    # seconds between stop-file / suspend checks while holding
SUSPEND_JUMP = 90                # a wall-clock jump larger than this (seconds) means the PC slept
SLEEP_GAP = 5                    # Windows: tick count minus unbiased interrupt time above this (s) = the PC slept
                                 # (one clock source, so only sleep separates them; a short sleep before the next
                                 # trigger must still end the hold)
NET_RETRY_SECONDS = 45           # the network may not be up right after a wake
NET_RETRY_STEP = 5
ACK_TEXT = "PC is awake"
LOG_LIMIT = 200 * 1024
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
_TOPIC_RE = re.compile(r"vw-[A-Za-z0-9_-]{20,80}")
_WORD_RE = re.compile(r"[A-Za-z0-9_-]{8,80}")


class CheckinError(Exception):
    """A user-facing failure (bad option, mailbox unreachable, schtasks refused)."""


# --------------------------------------------------------------------------- seams

def data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "vobank-wake")


def config_path() -> str:
    return os.path.join(data_dir(), "checkin.json")


def log_path() -> str:
    return os.path.join(data_dir(), "checkin.log")


def hold_path() -> str:
    return os.path.join(data_dir(), "checkin-hold.json")


def stop_path() -> str:
    return os.path.join(data_dir(), "checkin-hold.stop")


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _monotonic() -> float:
    return time.monotonic()


def _now() -> float:
    return time.time()


def _run(argv: List[str]) -> Tuple[int, str, str]:
    """Runs a system command (argv[0] absolute, from winpaths).  rc 127 = missing, 124 = timeout."""
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=60, env=winpaths.clean_env())
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 126, "", str(e)

    def dec(b: bytes) -> str:
        for enc in ("utf-8", "utf-16"):
            try:
                if enc == "utf-16" and b[:2] not in (b"\xff\xfe", b"\xfe\xff"):
                    continue
                return b.decode(enc)
            except UnicodeDecodeError:
                pass
        return b.decode("cp437", "replace")
    return p.returncode, dec(p.stdout), dec(p.stderr)


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("refusing a redirect to a non-HTTPS address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Body(bytes):
    """Complete JSON lines read so far; ``truncated`` is set when the size cap stopped the read; ``date`` is the
    server's HTTP ``Date`` header (epoch seconds) or None."""
    truncated = False
    date: Optional[float] = None


def _parse_http_date(v: Optional[str]) -> Optional[float]:
    try:
        d = email.utils.parsedate_to_datetime(v) if v else None
        return d.timestamp() if d is not None and d.tzinfo is not None else None
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def _http_get(url: str, timeout: float = HTTP_TIMEOUT, cap: int = RESPONSE_CAP) -> bytes:
    """GET with TLS verification, a timeout and a size cap; raises CheckinError.

    Reads line by line and keeps complete lines up to ``cap`` bytes; the rest is dropped and ``.truncated`` is set."""
    if not url.lower().startswith("https://"):
        raise CheckinError("only https:// addresses are used")
    opener = urllib.request.build_opener(_HttpsOnly)
    req = urllib.request.Request(url, headers={"User-Agent": "vobank-wake-checkin"})
    chunks: List[bytes] = []
    total = 0
    truncated = False
    date = None
    try:
        with opener.open(req, timeout=timeout) as r:
            date = _parse_http_date(r.headers.get("Date") if getattr(r, "headers", None) is not None else None)
            while True:
                line = r.readline(cap + 1)
                if not line:
                    break
                if total + len(line) > cap:
                    truncated = True
                    break
                chunks.append(line)
                total += len(line)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise CheckinError("mailbox unreachable: %s" % e)
    body = _Body(b"".join(chunks))
    body.truncated = truncated
    body.date = date
    return body


def _http_post(url: str, text: str, timeout: float = HTTP_TIMEOUT) -> None:
    if not url.lower().startswith("https://"):
        raise CheckinError("only https:// addresses are used")
    opener = urllib.request.build_opener(_HttpsOnly)
    req = urllib.request.Request(url, data=text.encode("utf-8"), method="POST",
                                 headers={"User-Agent": "vobank-wake-checkin"})
    try:
        with opener.open(req, timeout=timeout) as r:
            r.read(RESPONSE_CAP)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        raise CheckinError("could not publish: %s" % e)


def _set_execution_state(flags: int) -> int:
    """SetThreadExecutionState (the thread that calls it must stay alive for the request to hold)."""
    try:
        import ctypes
        return int(ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags)))  # type: ignore[attr-defined]
    except Exception:
        return 0


def _awake_clocks() -> Optional[Tuple[float, float]]:
    """Windows: (GetTickCount64 incl. sleep, QueryUnbiasedInterruptTime excl. sleep), both in seconds; else None.
    Neither is touched by clock corrections (w32time), unlike the wall clock."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        k.GetTickCount64.restype = ctypes.c_uint64
        u = ctypes.c_uint64(0)
        if not k.QueryUnbiasedInterruptTime(ctypes.byref(u)):
            return None
        return k.GetTickCount64() / 1000.0, u.value / 1e7
    except Exception:
        return None


def _proc_start(pid: int) -> Optional[int]:
    """The process creation time (Windows FILETIME ticks; Linux /proc start ticks) or None when unknown."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            k.OpenProcess.restype = ctypes.c_void_p
            h = k.OpenProcess(0x1000, False, int(pid))
            if not h:
                return None
            try:
                t = [wintypes.FILETIME() for _ in range(4)]
                if not k.GetProcessTimes(ctypes.c_void_p(h), *[ctypes.byref(x) for x in t]):
                    return None
                return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
            finally:
                k.CloseHandle(ctypes.c_void_p(h))
        except Exception:
            return None
    try:
        with open("/proc/%d/stat" % int(pid), encoding="utf-8") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _holder_alive(h: Dict[str, Any]) -> bool:
    """The holder is alive AND is the same process (a reused pid has another creation time)."""
    if not _pid_alive(h["pid"]):
        return False
    rec = h.get("ctime")
    if not isinstance(rec, int) or isinstance(rec, bool):
        return True
    cur = _proc_start(h["pid"])
    return cur == rec   # a creation time was recorded: a process we cannot read is not our holder


def _pid_alive(pid: int) -> bool:
    """Is a process with this pid running?  Unknown answers count as alive."""
    if sys.platform == "win32":
        try:
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            k.OpenProcess.restype = ctypes.c_void_p
            h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return ctypes.get_last_error() == 5      # access denied: it exists
            try:
                code = ctypes.c_uint32(0)
                if not k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code)):
                    return True
                return code.value == 259                    # STILL_ACTIVE
            finally:
                k.CloseHandle(ctypes.c_void_p(h))
        except Exception:
            return True
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


# --------------------------------------------------------------------------- config / log

def new_topic() -> str:
    t = "vw-" + re.sub(r"[^A-Za-z0-9_-]", "", secrets.token_urlsafe(24))
    return t


def new_word() -> str:
    return "wake-" + re.sub(r"[^A-Za-z0-9_-]", "", secrets.token_urlsafe(12))


def check_server(server: str) -> str:
    s = (server or "").strip().rstrip("/")
    u = urllib.parse.urlsplit(s)
    if u.scheme != "https" or not u.hostname or u.query or u.fragment or u.username or u.password:
        raise CheckinError("--server must be a plain https:// address, e.g. https://ntfy.example.org")
    return s


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def validate_config(cfg: Any) -> Dict[str, Any]:
    """Checks every field's type and range; raises CheckinError naming the bad one."""
    def bad(k: str, why: str):
        raise CheckinError("%s: bad value for '%s' (%s); fix the file or run `checkin enable --rotate`"
                           % (config_path(), k, why))
    if not isinstance(cfg, dict):
        raise CheckinError("%s is damaged; run `checkin enable --rotate`" % config_path())
    if not isinstance(cfg.get("topic"), str) or not _TOPIC_RE.fullmatch(cfg["topic"]):
        bad("topic", "vw- plus 20..80 letters, digits, _ or -")
    if not isinstance(cfg.get("word"), str) or not _WORD_RE.fullmatch(cfg["word"]):
        bad("word", "8..80 letters, digits, _ or -")
    if "server" in cfg and cfg["server"] is not None:
        if not isinstance(cfg["server"], str):
            bad("server", "a https:// address")
        try:
            cfg["server"] = check_server(cfg["server"])
        except CheckinError:
            bad("server", "a plain https:// address")
    else:
        cfg["server"] = DEFAULT_SERVER
    if "every" in cfg and not (isinstance(cfg["every"], int) and not isinstance(cfg["every"], bool)
                               and MIN_EVERY <= cfg["every"] <= MAX_EVERY):
        bad("every", "a whole number %d..%d" % (MIN_EVERY, MAX_EVERY))
    if "stay" in cfg and not (_num(cfg["stay"]) and 0.5 <= cfg["stay"] <= 24):
        bad("stay", "a number of hours 0.5..24")
    if "wake_grace" in cfg and not (_num(cfg["wake_grace"]) and 0 <= cfg["wake_grace"] <= 240):
        bad("wake_grace", "minutes 0..240")
    if "baseline_source" in cfg and cfg["baseline_source"] not in ("pc", "server"):
        bad("baseline_source", "pc or server")
    for k in ("last_id", "last_error"):
        if k in cfg and not isinstance(cfg[k], str):
            bad(k, "text")
    if "disabled" in cfg and not isinstance(cfg["disabled"], bool):
        bad("disabled", "true or false")
    for k in ("last_check", "last_wake", "last_msg_time", "baseline_time", "clock_offset"):
        if k in cfg and not _num(cfg[k]):
            bad(k, "a number")
    return cfg


def load_config() -> Optional[Dict[str, Any]]:
    try:
        with open(config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise CheckinError("cannot read %s: %s; start over with `checkin enable --rotate` (a new phone button)"
                           % (config_path(), e))
    return validate_config(cfg)


def save_config(cfg: Dict[str, Any]) -> None:
    os.makedirs(data_dir(), exist_ok=True)
    # a unique name per save (two processes or threads must not share one temp file), in the same folder so that
    # os.replace stays atomic on one volume
    tmp = "%s.%d.%s.tmp" % (config_path(), os.getpid(), os.urandom(4).hex())
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cfg, f, indent=2)
            f.flush()
            os.fsync(f.fileno())   # a power cut right after a check must not leave an empty file
        for attempt in range(20):   # Windows refuses the rename while another process has the file open (status, test)
            try:
                os.replace(tmp, config_path())
                return
            except PermissionError as e:
                if attempt == 19:
                    log("could not save %s: %s" % (config_path(), e))
                    raise CheckinError("could not save %s: %s" % (config_path(), e))
                _sleep(0.1)
    except OSError as e:
        log("could not save %s: %s" % (config_path(), e))
        raise CheckinError("could not save %s: %s" % (config_path(), e))
    finally:
        try:
            os.remove(tmp)   # still there only after a failure (a successful replace moved it)
        except OSError:
            pass


POLL_FIELDS = ("last_id", "last_msg_time", "last_check", "last_error", "last_wake", "clock_offset", "baseline_time",
               "baseline_source")


def save_poll_state(cfg: Dict[str, Any]) -> bool:
    """Write back only what a check changed, into the file as it is NOW: `enable --rotate` or `disable --forget` may
    have run meanwhile (a poll can take ~55 s on a bad network), and a stale copy must never undo them.  Skips the
    write when the file is gone or holds another topic/word.  Returns whether it wrote."""
    try:
        cur = load_config()
    except CheckinError:
        return False
    if (cur is None or cur.get("topic") != cfg.get("topic") or cur.get("word") != cfg.get("word")
            or cur.get("disabled")):
        return False
    # the mailbox position and the floor only move forward: `checkin test` (or another check) may have advanced them
    # meanwhile, and an older copy must not bring an already handled or ignored message back
    if (cfg.get("last_msg_time") or 0) >= (cur.get("last_msg_time") or 0):
        for k in ("last_id", "last_msg_time"):
            if k in cfg:
                cur[k] = cfg[k]
    rebased = (cfg.get("_rebased_from") is not None and cur.get("baseline_source") == "pc"
               and cur.get("baseline_time") == cfg.get("_rebased_from"))   # this check moved the same PC floor
    if rebased or (cfg.get("baseline_time") or 0) > (cur.get("baseline_time") or 0):
        cur["baseline_time"] = cfg["baseline_time"]
        if "baseline_source" in cfg:
            cur["baseline_source"] = cfg["baseline_source"]
    for k in ("last_check", "last_error", "last_wake", "clock_offset"):
        if k in cfg:
            cur[k] = cfg[k]
        else:
            cur.pop(k, None)
    cur.pop("_rebased_from", None)
    save_config(cur)
    return True


def log(line: str) -> None:
    """Append a timestamped line to checkin.log (trimmed to its tail when it grows); never raises."""
    try:
        os.makedirs(data_dir(), exist_ok=True)
        p = log_path()
        if os.path.exists(p) and os.path.getsize(p) > LOG_LIMIT:
            with open(p, "rb") as f:
                f.seek(-LOG_LIMIT // 2, os.SEEK_END)
                tail = f.read()
            with open(p, "wb") as f:
                f.write(tail[tail.find(b"\n") + 1:])
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_now()))
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s %s\n" % (stamp, line))
    except OSError:
        pass


def mask(topic: str) -> str:
    return topic if len(topic) < 12 else "%s...%s" % (topic[:5], topic[-3:])


# --------------------------------------------------------------------------- the task

def package_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def python_for_task() -> str:
    """The running interpreter; pythonw.exe next to it when present (no console window every N minutes)."""
    exe = os.path.abspath(sys.executable)
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.path.basename(exe).lower() == "python.exe" and os.path.exists(w) else exe


RUN_LIMIT_H = 24     # Task Scheduler's limit for one run (several holds can follow each other after sleeps)
RUN_BUDGET_H = 22    # what run_check lets its holds use in one run, so the scheduler never kills a hold


def _iso_hours(stay: float) -> str:
    """The task's ExecutionTimeLimit: one run may hold, sleep and hold again, so it is a fixed day, not stay-based."""
    return "PT%dH0M" % RUN_LIMIT_H


def build_task_xml(python: str, workdir: str, every: int, stay: float, user: Optional[str],
                   start: Optional[str] = None) -> str:
    """Task Scheduler XML: every ``every`` minutes while the user is logged on (no password), wakes the PC."""
    start = start or time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(_now()))
    uid = "      <UserId>%s</UserId>\n" % escape(user) if user else ""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>vobank-wake check-in: wakes the PC and looks for the phone's wake word</Description>
  </RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <Repetition>
        <Interval>PT{int(every)}M</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
{uid}      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>false</StartWhenAvailable>
    <AllowHardTerminate>true</AllowHardTerminate>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>{_iso_hours(stay)}</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python)}</Command>
      <Arguments>-E -s -m vobank_wake checkin run</Arguments>
      <WorkingDirectory>{escape(workdir)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def schtasks_create_argv(xml_path: str) -> List[str]:
    return [winpaths.system_exe("schtasks.exe"), "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"]


def schtasks_delete_argv() -> List[str]:
    return [winpaths.system_exe("schtasks.exe"), "/Delete", "/TN", TASK_NAME, "/F"]


def schtasks_query_argv() -> List[str]:
    return [winpaths.system_exe("schtasks.exe"), "/Query", "/TN", TASK_NAME, "/XML"]


def task_info(run=None) -> Tuple[bool, Optional[bool], Optional[int]]:
    """(task present, WakeToRun on, interval minutes) from the task's own XML."""
    rc, out, _ = (run or _run)(schtasks_query_argv())
    if rc != 0 or "<Task" not in out:
        return False, None, None
    wake = re.search(r"<WakeToRun>\s*(\w+)\s*</WakeToRun>", out)
    iv = re.search(r"<Interval>\s*PT(?:(\d+)H)?(?:(\d+)M)?\s*</Interval>", out)
    minutes = (int(iv.group(1) or 0) * 60 + int(iv.group(2) or 0)) if iv else None
    return True, (wake.group(1).lower() == "true") if wake else False, minutes


def task_paths(run=None) -> Tuple[Optional[str], Optional[str]]:
    """(Command, WorkingDirectory) of the task, from its XML; (None, None) when absent or unreadable."""
    rc, out, _ = (run or _run)(schtasks_query_argv())
    if rc != 0 or "<Task" not in out:
        return None, None
    cmd = re.search(r"<Command>\s*(.*?)\s*</Command>", out, re.S)
    wd = re.search(r"<WorkingDirectory>\s*(.*?)\s*</WorkingDirectory>", out, re.S)
    unq = lambda m: html.unescape(m.group(1)).strip().strip('"') if m else None   # noqa: E731
    c, w = unq(cmd), unq(wd)
    # schtasks prints through the console code page when piped: a path with letters outside it comes back with "?"
    # (or U+FFFD) and cannot be checked; report it as unknown rather than as missing
    bad = lambda x: x is not None and ("?" in x or "�" in x)   # noqa: E731
    return (None if bad(c) else c), (None if bad(w) else w)


def enable_hint(extra: str = "") -> str:
    """How to (re)create the task: the plugin's launcher by absolute path (the plain name is not on PATH)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    launcher = os.path.join(root, "launcher", "vobank-wake.cmd" if os.name == "nt" else "vobank-wake")
    tail = "checkin enable" + (" " + extra if extra else "")
    return ('/wake:setup in Claude Code, or in PowerShell: & "%s" %s (in cmd without the "& ")' % (launcher, tail)
            if os.name == "nt" else '/wake:setup in Claude Code, or "%s" %s' % (launcher, tail))


# --------------------------------------------------------------------------- mailbox

def poll_url(cfg: Dict[str, Any]) -> str:
    since = cfg.get("last_id") or "%dm" % (2 * int(cfg.get("every", DEFAULT_EVERY)) + int(cfg.get("wake_grace", 15)))
    return "%s/%s/json?poll=1&since=%s" % (cfg["server"], cfg["topic"], urllib.parse.quote(str(since), safe=""))


def publish_url(cfg: Dict[str, Any]) -> str:
    return "%s/%s" % (cfg["server"], cfg["topic"])


def phone_url(cfg: Dict[str, Any]) -> str:
    return "%s/%s/publish?message=%s" % (cfg["server"], cfg["topic"], urllib.parse.quote(cfg["word"], safe=""))


def parse_messages(body: bytes, word: str, last_id: Optional[str] = None,
                   last_time: Optional[int] = None,
                   dropped: Optional[List[Dict[str, Any]]] = None) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(newest wake message or None, newest message of any kind or None) from ntfy's JSON lines.

    Bad lines, non-message events and other texts are ignored.  A wake message counts only when its text equals the
    wake word exactly and it is not the already handled one (same id) nor older than it."""
    wake = newest = None
    for raw in body.decode("utf-8", "replace").splitlines():
        try:
            m = json.loads(raw)
        except ValueError:
            continue
        if (not isinstance(m, dict) or m.get("event") != "message" or not isinstance(m.get("id"), str)
                or not isinstance(m.get("time"), int) or isinstance(m.get("time"), bool)
                or not isinstance(m.get("message"), str)):
            continue
        if newest is None or m["time"] >= newest["time"]:
            newest = m
        if m["message"] != word or m["id"] == last_id:
            continue
        if last_time is not None and m["time"] < last_time:
            if dropped is not None:
                dropped.append(m)
            continue
        if wake is None or m["time"] >= wake["time"]:
            wake = m
    return wake, newest


def poll_once(cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One mailbox read; updates last_id/last_msg_time in ``cfg`` (caller saves); returns the wake message.

    A wake older than 2 * ``every`` + ``wake_grace`` minutes (it survives one missed check) is dropped (the PC was not
    reachable then; press again).  Ages are measured on the ntfy server's clock (HTTP ``Date``), else the PC's."""
    body = _http_get(poll_url(cfg), HTTP_TIMEOUT, RESPONSE_CAP)
    server_now = getattr(body, "date", None)
    global LAST_POLL
    if server_now is not None:
        cfg["clock_offset"] = round(server_now - _now(), 1)   # server minus PC: used when a hold ends
    # (server time of this poll, monotonic clock then): a hold's end is placed on the server's clock from these, so a
    # PC clock corrected during the hold cannot move it
    LAST_POLL = (float(server_now) if server_now is not None
                 else _now() + float(cfg.get("clock_offset", 0) or 0), _monotonic())
    if cfg.get("baseline_source") == "pc" and server_now is not None:
        # the PC clock may be off: keep the moment of enable, moved onto the server's clock by the measured offset
        # (replacing it with "now" would drop a press made between an offline enable and this first good poll)
        cfg["_rebased_from"] = cfg["baseline_time"]   # (not saved) lets save_poll_state accept this one move back
        cfg["baseline_time"] = int(cfg["baseline_time"] + (server_now - _now())) - 60
        cfg["baseline_source"] = "server"
    floor = [t for t in (cfg.get("last_msg_time"), cfg.get("baseline_time")) if t is not None]
    dropped: List[Dict[str, Any]] = []
    wake, newest = parse_messages(body, cfg["word"], cfg.get("last_id"), max(floor) if floor else None, dropped)
    for m in dropped:
        log("ignored: older than the baseline (message %s from %s)" % (m["id"], _ts(m["time"])))
    if getattr(body, "truncated", False):
        log("mailbox answer truncated at %d bytes; processed up to the last complete message" % RESPONSE_CAP)
    if newest is not None:
        cfg["last_id"], cfg["last_msg_time"] = newest["id"], newest["time"]
    if wake is not None:
        limit = (2 * cfg.get("every", DEFAULT_EVERY) + cfg.get("wake_grace", DEFAULT_GRACE)) * 60
        if (_now() if server_now is None else server_now) - wake["time"] > limit:
            log("ignored a wake word from %s: older than %d min (the PC was off or signed out; press again)"
                % (_ts(wake["time"]), limit // 60))
            wake = None
    return wake


def poll_with_retry(cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Like poll_once, but while the network is still coming up after a wake retries for ~45 s."""
    t0 = _monotonic()
    while True:
        try:
            return poll_once(cfg)
        except CheckinError:
            if _monotonic() - t0 + NET_RETRY_STEP > NET_RETRY_SECONDS:
                raise
            _sleep(NET_RETRY_STEP)


def publish(cfg: Dict[str, Any], text: str) -> None:
    _http_post(publish_url(cfg), text)


# --------------------------------------------------------------------------- keep awake

def _rm(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def hold_info() -> Optional[Dict[str, Any]]:
    """The running hold (pid, start, end) or None; a record whose holder is dead (or another process now has its pid)
    is stale."""
    h = _hold_record()
    return h if h is not None and _holder_alive(h) else None


def hold_ended() -> bool:
    """True when a hold record is left but its holder process is gone (the record is then removed)."""
    h = _hold_record()
    if h is not None and not _holder_alive(h):
        _rm(hold_path())   # a crash, kill or power loss left it: shown once, then gone
        return True
    return False


def _hold_record() -> Optional[Dict[str, Any]]:
    try:
        with open(hold_path(), encoding="utf-8") as f:
            h = json.load(f)
    except (OSError, ValueError):
        return None
    if not (isinstance(h, dict) and _num(h.get("end")) and _num(h.get("start")) and isinstance(h.get("pid"), int)):
        return None
    if isinstance(h.get("ctime"), int) and not isinstance(h.get("ctime"), bool):
        return h   # pid + creation time decide; the end time would hide a live holder after a forward clock correction
    return h if h["end"] > _now() else None   # no creation time recorded: the end time is all we have


def request_release() -> bool:
    """Asks a running hold to end (creates the stop file the holder polls); False when no hold is active."""
    if hold_info() is None:
        return False
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(stop_path(), "w", encoding="utf-8") as f:
            f.write("stop\n")
    except OSError:
        return False
    return True


LAST_HOLD_END: Optional[float] = None   # monotonic time the last hold ended (for "slept": the last moment awake)
LAST_POLL: Optional[Tuple[float, float]] = None   # (server time, monotonic time) of the last successful poll


def keep_awake(hours: float) -> str:
    """Hold SYSTEM_REQUIRED for ``hours`` in this thread, then release it.

    Returns "none", "done", "stopped" (``checkin release``) or "slept" (the PC was put to sleep on purpose, so the
    hold ends and the process exits).  Windows: tick count (counts sleep) minus unbiased interrupt time (does not)
    grew by more than SLEEP_GAP (5 s); elsewhere the wall clock outran the monotonic clock.  A clock correction is no sleep."""
    if hours <= 0:
        return "none"
    _rm(stop_path())
    start = _now()
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(hold_path(), "w", encoding="utf-8", newline="\n") as f:
            rec = {"pid": os.getpid(), "start": start, "end": start + hours * 3600}
            ct = _proc_start(os.getpid())
            if ct is not None:
                rec["ctime"] = ct
            json.dump(rec, f)
    except OSError:
        pass
    _set_execution_state(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    reason = "done"
    hold_end = None
    try:
        end = _monotonic() + hours * 3600
        while True:
            left = end - _monotonic()
            if left <= 0:
                break
            c0, w0, m0 = _awake_clocks(), _now(), _monotonic()
            _sleep(min(float(HOLD_STEP), left))
            c1 = _awake_clocks()
            if c0 is not None and c1 is not None:
                slept = (c1[0] - c0[0]) - (c1[1] - c0[1]) > SLEEP_GAP
            else:
                dw, dm = _now() - w0, _monotonic() - m0
                slept = dw - dm > SUSPEND_JUMP or dw > HOLD_STEP + SUSPEND_JUMP
            if slept:
                reason = "slept"
                hold_end = m0   # the last moment the PC was known awake: a press made during the sleep still counts
                break
            if os.path.exists(stop_path()):
                reason = "stopped"
                break
    finally:
        global LAST_HOLD_END
        LAST_HOLD_END = hold_end if hold_end is not None else _monotonic()
        _set_execution_state(ES_CONTINUOUS)
        _rm(stop_path())
        _rm(hold_path())
    return reason


def run_check(cfg: Dict[str, Any], stay: Optional[float] = None) -> str:
    """One check-in.  Returns "woke", "nothing" or "error".  ``stay`` overrides the stored hours (0: no hold).

    When a hold ends because the PC was put to sleep, the scheduled trigger that woke it again was skipped while this
    process still ran (IgnoreNew), so it checks the mailbox once more right away: a press made during that sleep is
    answered now, not one interval later."""
    result = "nothing"
    t0 = _now()
    for _ in range(48):   # each pass is a full hold or a sleep; bounded anyway
        left_h = RUN_BUDGET_H - (_now() - t0) / 3600.0
        if left_h < 0.05:
            log("this run's time budget is used up; the next scheduled check continues")
            return result
        want = float(cfg.get("stay", DEFAULT_STAY)) if stay is None else stay
        reason = _check_once(cfg, min(want, left_h) if want > 0 else want)
        if reason in ("error", "nothing"):
            return result if result == "woke" else reason
        result = "woke"
        if reason != "slept":
            return result
        cfg = load_config()
        if cfg is None:   # disabled (and forgotten) meanwhile
            return result
    return result


def _save_state(cfg: Dict[str, Any]) -> Optional[bool]:
    """save_poll_state that never raises: None when the file could not be written (logged by save_config)."""
    try:
        return save_poll_state(cfg)
    except CheckinError:
        return None


def _check_once(cfg: Dict[str, Any], stay: Optional[float]) -> str:
    """Poll once; on a wake, hold and return the hold's end reason; else "nothing" / "error"."""
    hours = float(cfg.get("stay", DEFAULT_STAY)) if stay is None else stay
    cfg["last_check"] = int(_now())
    try:
        wake = poll_with_retry(cfg)
    except CheckinError as e:
        cfg["last_error"] = str(e)
        _save_state(cfg)
        log("check failed: %s" % e)
        return "error"
    cfg.pop("last_error", None)
    if wake is None:
        if _save_state(cfg) is None:
            return "error"
        log("no wake word")
        return "nothing"
    cfg["last_wake"] = int(_now())
    saved = _save_state(cfg)
    if saved is None:   # the message could not be remembered: holding now would replay it at the next check
        log("wake word received, but checkin.json could not be written: not holding (see the error above)")
        return "error"
    if not saved:   # remember the message BEFORE holding, so a crash cannot replay it
        # enable --rotate or disable --forget ran during this poll: that button is no longer valid, so no hold
        log("wake word received, but the check-in settings changed meanwhile (rotate/disable): not holding")
        return "nothing"
    log("wake word received (message %s); keeping the PC awake for %s h" % (wake["id"], hours))
    try:
        publish(cfg, ACK_TEXT)
    except CheckinError as e:
        log("acknowledgement not sent: %s" % e)
    global LAST_HOLD_END
    LAST_HOLD_END = None
    reason = keep_awake(hours)
    if reason != "none":
        # presses made while the PC was already awake are not new wakes: the floor moves to the end of the hold, on
        # the server's clock (poll time + awake time since), so a sleep or release is not undone at the next check
        try:
            fresh = load_config()
            if fresh is not None:   # None: disabled with --forget during the hold; never write the old secret back
                if LAST_POLL is not None and LAST_HOLD_END is not None:
                    fresh["baseline_time"] = int(LAST_POLL[0] + (LAST_HOLD_END - LAST_POLL[1]))
                    fresh["baseline_source"] = "server" if "clock_offset" in fresh else "pc"
                else:
                    fresh["baseline_time"] = int(_now() + float(fresh.get("clock_offset", 0) or 0))
                try:
                    save_config(fresh)
                except CheckinError:
                    _sleep(1)   # a brief lock (antivirus, status); the hold has ended either way
                    save_config(fresh)
        except CheckinError as e:
            log("could not move the floor: %s" % e)
    log({"done": "stay period over", "none": "no hold requested",
         "stopped": "hold released by `checkin release`",
         "slept": "the PC went to sleep; hold released"}.get(reason, reason))
    return reason


# --------------------------------------------------------------------------- doctor

def _chk(cid: str, status: str, what: str, fix: Optional[str] = None) -> Dict[str, Any]:
    return {"id": cid, "status": status, "what": what, "fix": fix}


def _ac_index(text: str) -> Optional[int]:
    m = re.search(r"Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)", text)
    return int(m.group(1), 16) if m else None


def sleep_states(text: str) -> Tuple[List[str], List[str]]:
    """(available, unavailable) sleep state names from ``powercfg /a`` (English or Russian output keeps the
    "(S3)" / "(S0 Low Power Idle)" / "Hibernate" tokens; we look at those only)."""
    avail: List[str] = []
    other: List[str] = []
    cur = avail
    for line in text.splitlines():
        s = line.strip()
        low = s.lower()
        if "not available" in low or "недоступ" in low or "не поддерж" in low:
            cur = other
            continue
        if re.search(r"\(S[0-5]\b|\bhibernate\b|\bгибернац", s, re.I) and not low.startswith(("the following", "следующие")):
            cur.append(s)
    return avail, other


def doctor_checks(run=None, force: bool = False) -> List[Dict[str, Any]]:
    """Read-only checks for check-in mode.  Without ``force`` they appear only when check-in is set up."""
    run = run or _run
    try:
        cfg = load_config()
    except CheckinError as e:
        return [_chk("checkin_config", "FAIL", str(e), "run: " + enable_hint("--rotate") + " (a new topic and word: save the new phone button)")]
    if cfg is None and not force:
        return []
    out: List[Dict[str, Any]] = []
    if cfg is not None and cfg.get("disabled"):
        return [_chk("checkin_task", "ok", "check-in is disabled by the user (`checkin enable` turns it back on)")]
    present, wake, minutes = task_info(run)
    if present:
        cmd, wd = task_paths(run)
        missing = [x for x in (cmd, wd) if x and not os.path.exists(x)]
        if wd and os.path.isdir(wd) and not os.path.isdir(os.path.join(wd, "vobank_wake")):
            missing.append(os.path.join(wd, "vobank_wake"))
        if missing:
            out.append(_chk("checkin_paths", "FAIL", "the check-in task points to %s, which no longer exists (the "
                            "plugin or Python was updated or moved): every check fails silently" % ", ".join(missing),
                            "run: " + enable_hint() + " (recreates the task for this version)"))
    if not present:
        out.append(_chk("checkin_task", "FAIL" if cfg else "warn", "the check-in task is not present",
                        "run: " + enable_hint()))
    elif not wake:
        out.append(_chk("checkin_task", "FAIL", "the check-in task does not have 'Wake the computer to run this task'",
                        "run: " + enable_hint() + " (recreates it)"))
    else:
        out.append(_chk("checkin_task", "ok", "check-in task present, wakes the PC every %s min" % (minutes or "?")))
    pc = winpaths.system_exe("powercfg.exe")
    rc, txt, _ = run([pc, "/q", "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE"])
    idx = _ac_index(txt) if rc == 0 else None
    if idx is None:
        out.append(_chk("checkin_wake_timers", "warn", "could not read the wake-timer setting",
                        "run: powercfg /q SCHEME_CURRENT SUB_SLEEP RTCWAKE"))
    elif idx == 1:
        out.append(_chk("checkin_wake_timers", "ok", "wake timers are allowed on AC power"))
    else:
        out.append(_chk("checkin_wake_timers", "FAIL",
                        "wake timers are %s on AC power" % ("important-only" if idx == 2 else "disabled"),
                        "run: powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1 "
                        "& powercfg /setactive SCHEME_CURRENT"))
    rc, txt, _ = run([pc, "/a"])
    if rc != 0:
        out.append(_chk("checkin_sleep", "warn", "could not read the available sleep states", "run: powercfg /a"))
    else:
        avail, _ = sleep_states(txt)
        joined = " ".join(avail)
        if re.search(r"\(S3\)", joined):
            out.append(_chk("checkin_sleep", "ok", "Sleep (S3) is available"))
        elif re.search(r"S0 Low Power Idle", joined, re.I):
            out.append(_chk("checkin_sleep", "warn", "this PC uses Modern Standby; the hold may not notice a sleep "
                            "- use `checkin release` before putting it to sleep",
                            "run: " + enable_hint().replace("checkin enable", "checkin test") + ", then sleep the PC"))
        else:
            out.append(_chk("checkin_sleep", "FAIL", "no Sleep state is available (only hibernate or none)",
                            "enable S3 / 'Sleep' in the BIOS, or use a device at home"))
    rc, txt, _ = run([pc, "/q", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"])
    sb = _ac_index(txt) if rc == 0 else None
    if sb is None:
        out.append(_chk("checkin_sleep_after", "warn", "could not read 'Sleep after' on AC",
                        "run: powercfg /q SCHEME_CURRENT SUB_SLEEP STANDBYIDLE"))
    elif sb == 0:
        out.append(_chk("checkin_sleep_after", "warn",
                        "Sleep after: Never - after a wake the PC stays on until you put it to sleep",
                        "set it, e.g. 30 minutes: powercfg /change standby-timeout-ac 30 (changes your active power "
                        "plan; normally no administrator rights needed, if refused run it from an elevated prompt "
                        "or use Settings > System > Power)"))
    else:
        out.append(_chk("checkin_sleep_after", "ok", "the PC sleeps after %d min idle on AC" % max(1, sb // 60)))
    rc, txt, _ = run([pc, "/q", "SCHEME_CURRENT", "SUB_SLEEP", "UNATTENDSLEEP"])
    un = _ac_index(txt) if rc == 0 else None            # hidden setting: skipped when it cannot be read
    if un == 0:
        out.append(_chk("checkin_unattended", "warn",
                        "the unattended sleep timeout is 0 (never): after a timer wake the PC may not go back to sleep",
                        "run: powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP UNATTENDSLEEP 120 "
                        "& powercfg /setactive SCHEME_CURRENT"))
    elif un:
        out.append(_chk("checkin_unattended", "ok", "unattended sleep timeout is %d s" % un))
    rc, txt, _ = run([pc, "/q", "SCHEME_CURRENT", "SUB_SLEEP", "HIBERNATEIDLE"])
    hib = _ac_index(txt) if rc == 0 else None
    if hib:
        out.append(_chk("checkin_hibernate", "warn",
                        "the PC turns Sleep into hibernate after %d min on AC (a hibernated PC may not wake on a timer)"
                        % max(1, hib // 60),
                        "run: powercfg /change hibernate-timeout-ac 0"))
    elif hib == 0:
        out.append(_chk("checkin_hibernate", "ok", "Sleep does not turn into hibernate on AC"))
    return out


# --------------------------------------------------------------------------- commands

def _every(v: str) -> int:
    try:
        n = int(v)
    except ValueError:
        raise argparse.ArgumentTypeError("minutes must be a whole number")
    if not MIN_EVERY <= n <= MAX_EVERY:
        raise argparse.ArgumentTypeError("--every must be %d..%d minutes" % (MIN_EVERY, MAX_EVERY))
    return n


def _stay(v: str) -> float:
    try:
        n = float(v)
    except ValueError:
        raise argparse.ArgumentTypeError("hours must be a number")
    if not 0 <= n <= MAX_STAY or 0 < n < MIN_STAY:
        raise argparse.ArgumentTypeError("--stay must be %g..%g hours" % (MIN_STAY, MAX_STAY))
    return n


def _current_user() -> Optional[str]:
    u = os.environ.get("USERNAME")
    d = os.environ.get("USERDOMAIN")
    return ("%s\\%s" % (d, u) if d else u) if u else None


def print_button(cfg: Dict[str, Any], out=None) -> None:
    from . import qr
    out = out or sys.stdout
    url = phone_url(cfg)
    print("\nPhone button (a secret, like a password; anyone with it can wake your PC, nothing more):", file=out)
    print("  " + url + "\n", file=out)
    try:
        qr.print_qr(url, out)
    except Exception as e:                      # a QR is a convenience only
        print("(QR not shown: %s)" % e, file=out)
    print("\nOn the phone: scan the code or open the link in Chrome (the page says the message was sent), then "
          "Chrome menu (three dots) -> Add to Home screen, name it 'Turn on PC'.\n"
          "Put the PC to Sleep (not Shut down). It checks the mailbox every %s min, so wake-up takes up to that long.\n"
          "To see the PC's answer open %s/%s on the phone." % (cfg["every"], cfg["server"], cfg["topic"]), file=out)


def cmd_enable(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="vobank_wake checkin enable")
    ap.add_argument("--every", type=_every, default=None, help="minutes between check-ins, 5..60 (default 10)")
    ap.add_argument("--stay", type=_stay, default=None, help="hours to keep the PC awake after a wake (default 3)")
    ap.add_argument("--server", default=None, help="your own ntfy server (https URL); default https://ntfy.sh")
    ap.add_argument("--rotate", action="store_true", help="new topic and wake word (the old phone button stops working)")
    a = ap.parse_args(argv)
    try:
        try:
            cfg = load_config()
        except CheckinError:
            if not a.rotate:
                raise   # the message says to use --rotate
            cfg = None  # a damaged file (power cut): --rotate starts over with a new topic and word
        if cfg is None or a.rotate:
            cfg = {"topic": new_topic(), "word": new_word(), "server": DEFAULT_SERVER}
        if a.server:
            cfg["server"] = check_server(a.server)
        if a.every is not None or "every" not in cfg:
            cfg["every"] = a.every or DEFAULT_EVERY
        if a.stay is not None or "stay" not in cfg:
            cfg["stay"] = DEFAULT_STAY if a.stay is None else a.stay
        cfg.pop("baseline_time", None)
        cfg.pop("baseline_source", None)
        cfg.pop("disabled", None)
        try:
            poll_once(cfg)          # baseline: whatever is in the mailbox now is not a wake request
        except CheckinError:
            cfg["baseline_time"] = int(_now())      # unreachable: ignore messages older than now
            cfg["baseline_source"] = "pc"           # replaced by the server's clock on the first good poll
        save_config(cfg)
        xml = build_task_xml(python_for_task(), package_root(), cfg["every"], float(cfg["stay"]), _current_user())
        xml_path = os.path.join(data_dir(), "checkin-task.xml")
        with open(xml_path, "w", encoding="utf-16", newline="\r\n") as f:
            f.write(xml)
        try:
            rc, out, err = _run(schtasks_create_argv(xml_path))
        finally:
            try:
                os.remove(xml_path)
            except OSError:
                pass
        if rc != 0:
            raise CheckinError("schtasks could not create the task: %s" % ((err or out).strip() or "rc %d" % rc))
    except CheckinError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    log("check-in enabled every %s min, stay %s h, server %s" % (cfg["every"], cfg["stay"], cfg["server"]))
    print("Check-in task created: every %s min, wakes the PC from Sleep, keeps it awake %s h after a wake word."
          % (cfg["every"], cfg["stay"]))
    print_button(cfg)
    print("\nTo test: run `checkin test` (no hold), or press the button now: the next check keeps the PC awake for "
          "%s h. End a hold any time with `checkin release`; putting the PC to sleep also ends it." % cfg["stay"])
    return 0


def cmd_run(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="vobank_wake checkin run")
    ap.add_argument("--stay", type=_stay, default=None, help="hours to keep the PC awake (default: the stored value)")
    a = ap.parse_args(argv)
    try:
        cfg = load_config()
    except CheckinError as e:
        log("config error: %s" % e)             # pythonw has no console: the log is the only place to see it
        print("error: %s" % e, file=sys.stderr)
        return 2
    if cfg is None:
        print("error: check-in is not set up; run `checkin enable`", file=sys.stderr)
        return 2
    if cfg.get("disabled"):
        log("check-in is disabled; nothing to do")
        return 0
    try:
        return 1 if run_check(cfg, a.stay) == "error" else 0
    except Exception as e:   # pythonw has no console: whatever went wrong must reach the log
        log("check-in run failed unexpectedly: %s: %s" % (type(e).__name__, e))
        return 1


def _ts(v: Any) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v)) if isinstance(v, (int, float)) else "never"


def cmd_status(argv: List[str]) -> int:
    argparse.ArgumentParser(prog="vobank_wake checkin status").parse_args(argv)
    try:
        cfg = load_config()
    except CheckinError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    present, wake, minutes = task_info()
    if cfg is None:
        print("check-in: not set up (no %s)" % config_path())
        print("task: %s" % ("present (but no config)" if present else "absent"))
        return 0
    print("server: %s" % cfg["server"])
    print("topic:  %s (masked)" % mask(cfg["topic"]))
    if cfg.get("disabled"):
        print("task:   disabled (run `checkin enable` to turn it back on)")
    else:
        print("task:   %s" % (("present, every %s min, wakes the PC: %s" % (minutes or "?", "yes" if wake else "NO"))
                              if present else "absent (run `checkin enable`)"))
    print("stay:   %s h" % cfg.get("stay", DEFAULT_STAY))
    h = hold_info()
    print("hold:   %s" % ("active, pid %s, since %s, until %s (end it: `checkin release`)"
                          % (h["pid"], _ts(h["start"]), _ts(h["end"])) if h else
                          "none (the last holder ended)" if hold_ended() else "none"))
    print("last check: %s" % _ts(cfg.get("last_check")))
    print("last wake:  %s" % _ts(cfg.get("last_wake")))
    if cfg.get("last_error"):
        print("last error: %s" % cfg["last_error"])
    return 0


def cmd_release(argv: List[str]) -> int:
    argparse.ArgumentParser(prog="vobank_wake checkin release").parse_args(argv)
    if request_release():
        print("Release requested: the holding process ends the hold within a few seconds.")
    else:
        print("No hold is active%s." % (" (the last holder ended)" if hold_ended() else ""))
    return 0


def cmd_disable(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(prog="vobank_wake checkin disable")
    ap.add_argument("--forget", action="store_true", help="also delete checkin.json (topic and wake word)")
    a = ap.parse_args(argv)
    if request_release():
        print("Active hold released.")
    present, _, _ = task_info()
    if present:
        rc, out, err = _run(schtasks_delete_argv())
        if rc != 0:
            print("error: schtasks could not delete the task: %s" % ((err or out).strip() or "rc %d" % rc),
                  file=sys.stderr)
            return 2
        print("Check-in task deleted.")
        log("check-in disabled")
    else:
        print("The check-in task was not present.")
    if a.forget:
        try:
            os.remove(config_path())
            print("Topic and wake word deleted (the old phone button no longer works).")
        except FileNotFoundError:
            pass
        except OSError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
    else:
        try:
            cur = load_config()
            if cur is not None:
                cur["disabled"] = True   # a check polling right now sees this and does not hold
                save_config(cur)
        except (CheckinError, OSError):
            pass
        print("Topic and wake word kept in %s (use --forget to delete)." % config_path())
    return 0


def cmd_test(argv: List[str]) -> int:
    argparse.ArgumentParser(prog="vobank_wake checkin test").parse_args(argv)
    try:
        cfg = load_config()
        if cfg is None:
            raise CheckinError("check-in is not set up; run `checkin enable`")
        if cfg.get("disabled"):
            raise CheckinError("check-in is disabled; run `checkin enable`")
        publish(cfg, cfg["word"])
    except CheckinError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    print("Published the wake word; checking the mailbox ...")
    res = run_check(cfg, stay=0)
    for _ in range(2):   # ntfy may batch writes (~1 s): an empty first read right after publishing is not a failure
        if res != "nothing":
            break
        _sleep(1.5)
        try:
            cfg = load_config() or cfg
        except CheckinError:
            pass   # keep the copy we have; the next read reports the damage
        res = run_check(cfg, stay=0)
    if res == "woke":
        print("OK: the loop works (publish -> mailbox -> check). The real task does the same every %s min." % cfg["every"])
        return 0
    # the test's own wake word may still be in the mailbox: move the floor past it, so the next scheduled check does
    # not hold the PC awake for a press nobody made
    try:
        fresh = load_config()
        if fresh is not None:
            if fresh.get("baseline_source") == "pc":
                # a PC-clock baseline is re-based by the first good poll (offset added there, minus 60 s): stay on the PC
                # clock here and keep 60 s of margin, so the test's own word stays below the floor
                fresh["baseline_time"] = int(_now()) + 61
            else:
                fresh["baseline_time"] = int(_now() + float(fresh.get("clock_offset", 0) or 0)) + 1
            save_config(fresh)
    except CheckinError as e:
        log("could not move the floor: %s" % e)
        print("warning: could not move the floor past the test message: %s" % e, file=sys.stderr)
    why = (cfg.get("last_error") or ("the check could not complete (checkin.json could not be written: see %s)"
                                     % log_path() if res == "error" else "nothing in the mailbox"))
    print("FAILED: the wake word was not found (%s)." % why,
          file=sys.stderr)
    return 1


def main(argv: List[str]) -> int:
    cmds = {"enable": cmd_enable, "run": cmd_run, "status": cmd_status, "disable": cmd_disable, "test": cmd_test,
            "release": cmd_release}
    if not argv or argv[0] not in cmds:
        print("usage: checkin {enable [--every 5..60] [--stay H] [--server URL] [--rotate] | run [--stay H] | status | "
              "disable [--forget] | test | release}")
        return 2
    return cmds[argv[0]](list(argv[1:]))
