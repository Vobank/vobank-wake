"""Windows PC side of vobank-wake: ``doctor`` (read-only), ``setup`` and ``undo``.

Every system command goes through :func:`_run`; registry access goes through the
object :data:`REG`; the admin test is :func:`_is_admin`.  Tests replace these three
(plus :func:`_is_windows`) with fakes, so nothing here needs to touch a real PC
under test.  Standard library only.

CLI (called by ``python -m vobank_wake``)::

    doctor [--json]
    setup [--project PATH] [--editor vs|code] [--dry-run] [--yes] [--logon-only]
    undo [--dry-run] [--logon-only]

``--logon-only`` needs no administrator: it writes (or undoes) only the sign-in entry of the current account.

Exit codes: doctor 0 (1 if some check is FAIL), setup/undo 0 ok, 1 error/declined,
2 not elevated or not Windows.  It never touches passwords, accounts, BitLocker,
and never disables the firewall.
"""
from __future__ import annotations

import argparse
import copy
import getpass
import glob
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from . import checkin, winpaths

RULE_NAME = "vobank-wake-rdp-tailscale"
RULE_DISPLAY = "vobank-wake RDP via Tailscale"
TAILSCALE_RANGE = "100.64.0.0/10"
RDP_PORT = 3389
TAILSCALE_ALIAS ="Tailscale"   # the Windows adapter name the Tailscale installer creates
UNKNOWN = "unknown"          # recorded in the undo record when a value could not be read before setup
REFUSED = "refused: "        # prefix of a plan warning that makes setup exit 1
RUN_VALUE = "vobank-wake-open"
TAILSCALE_V6 = "fd7a:115c:a1e0::/48"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
POWER_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
TS_KEY = r"SYSTEM\CurrentControlSet\Control\Terminal Server"
RDP_TCP_KEY = TS_KEY + r"\WinStations\RDP-Tcp"
NT_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
UNDO_KEY = r"SOFTWARE\Vobank\vobank-wake"   # HKLM: only administrators can create or write here
UNDO_VALUE = "undo"
LOGON_UNDO_VALUE = "logon-undo"   # HKCU, user-writable: ONLY {"run_entry": {"value": old}}, nothing else

BIOS_STEPS = [
    "Enable 'Wake on LAN' / 'Power On By PCI-E' (name varies by board) in the BIOS/UEFI.",
    "Disable 'ErP' / 'EuP' / 'Deep Sleep' power saving (it cuts power to the network card when off).",
    "Keep the PC on the wired network port (Ethernet); wake over Wi-Fi rarely works.",
    "Some boards also need 'Restore on AC power loss' or the NIC's 'Wake from S5' option on.",
]


# --------------------------------------------------------------------------- plumbing

def _is_windows() -> bool:
    """True on Windows (replaceable in tests)."""
    return os.name == "nt"


def _decode(raw: bytes) -> str:
    """Decode console output: UTF-8 first, then the OEM code page, then lossy."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        import ctypes
        cp = "cp%d" % ctypes.windll.kernel32.GetOEMCP()  # type: ignore[attr-defined]
        return raw.decode(cp)
    except Exception:
        return raw.decode("utf-8", "replace")


def _run(argv: List[str]) -> Tuple[int, str, str]:
    """The ONE place that runs a system command. Returns (rc, stdout, stderr).

    A missing program gives rc 127; a timeout gives rc 124.  argv[0] must be an absolute path from
    :mod:`winpaths` (never a bare name: elevated code does not search PATH); the child gets a cleaned environment.
    """
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=60, env=winpaths.clean_env())
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 126, "", str(e)
    return p.returncode, _decode(p.stdout), _decode(p.stderr)


def _is_admin() -> bool:
    """True when the process is elevated (replaceable in tests)."""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception:
        return False


class WinReg:
    """Thin winreg wrapper. ``get`` returns the value, or None when it does not exist."""

    def _hive(self, name: str) -> Any:
        import winreg
        return {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[name]

    def get(self, hive: str, path: str, name: str) -> Any:
        """Read a value; None if missing; OSError for other failures."""
        import winreg
        try:
            with winreg.OpenKey(self._hive(hive), path, 0, winreg.KEY_READ) as k:
                return winreg.QueryValueEx(k, name)[0]
        except FileNotFoundError:
            return None

    def set(self, hive: str, path: str, name: str, value: Any) -> None:
        """Write an int as REG_DWORD or a str as REG_SZ (creating the key)."""
        import winreg
        kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
        with winreg.CreateKeyEx(self._hive(hive), path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, kind, value)

    def delete(self, hive: str, path: str, name: str) -> None:
        """Delete a value if present."""
        import winreg
        try:
            with winreg.OpenKey(self._hive(hive), path, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
        except FileNotFoundError:
            pass


REG: Any = WinReg()


# PowerShell treats all of these as a single quote inside '...' strings; doubling one keeps it literal.
_PS_QUOTES = "'\u2018\u2019\u201a\u201b"


def _q(s: str) -> str:
    """Quote for a PowerShell single-quoted string: every single-quote character (U+0027, U+2018, U+2019,
    U+201A, U+201B) is doubled, so a value can never end the string. NUL is refused."""
    if "\x00" in s:
        raise ValueError("NUL in a value for PowerShell")
    return "'" + "".join(c + c if c in _PS_QUOTES else c for c in s) + "'"


def _ps(script: str) -> List[str]:
    """argv for a PowerShell command (changes)."""
    return [winpaths.powershell_exe(), "-NoProfile", "-Command", script]


def _psq(script: str) -> List[str]:
    """argv for a PowerShell query: output forced to UTF-8."""
    return _ps("[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script)


def _json(text: str) -> Any:
    """Parse JSON output; None if empty/invalid."""
    text = (text or "").strip().lstrip("\ufeff")
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _oneline(text: str) -> str:
    """First non-empty line of an error text."""
    for ln in (text or "").splitlines():
        if ln.strip():
            return ln.strip()
    return ""


def _as_list(v: Any) -> List[Any]:
    """PowerShell's ConvertTo-Json gives a bare object for one item and null for none."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _undo_where(hive: str = "HKLM") -> str:
    return "%s\\%s value %s" % (hive, UNDO_KEY, UNDO_VALUE)


def _package_root() -> str:
    """The plugin folder (it contains the vobank_wake package)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --------------------------------------------------------------------------- readers

ADAPTERS_PS = ("Get-NetAdapter -Physical | ForEach-Object { [pscustomobject]@{Name=[string]$_.Name;"
               "Status=[string]$_.Status;Mac=[string]$_.MacAddress;Media=[string]$_.PhysicalMediaType;"
               "Description=[string]$_.InterfaceDescription} } | ConvertTo-Json -Compress")


def read_adapters() -> Tuple[List[Dict[str, str]], Optional[str]]:
    """Physical network adapters, or ([], reason)."""
    rc, out, err = _run(_psq(ADAPTERS_PS))
    data = _json(out)
    if rc != 0 or data is None:
        return [], (_oneline(err) or "Get-NetAdapter returned nothing (rc=%s)" % rc)
    return _as_list(data), None


def pick_nic(adapters: List[Dict[str, str]]) -> Tuple[Optional[Dict[str, str]], bool]:
    """Choose the wired adapter (Up preferred). Returns (adapter, is_wifi_fallback)."""
    def wired(a: Dict[str, str]) -> bool:
        media = (a.get("Media") or "").lower()
        desc = (a.get("Description") or "").lower()
        return "802.3" in media and "wi-fi" not in desc and "wireless" not in desc
    w = [a for a in adapters if wired(a)]
    if w:
        w.sort(key=lambda a: 0 if (a.get("Status") or "").lower() == "up" else 1)
        return w[0], False
    wifi = [a for a in adapters if "802.11" in (a.get("Media") or "")]
    if wifi:
        wifi.sort(key=lambda a: 0 if (a.get("Status") or "").lower() == "up" else 1)
        return wifi[0], True
    return None, False


def read_ips(name: str) -> List[str]:
    """IPv4 addresses of an adapter (empty on failure)."""
    rc, out, _ = _run(_psq("@(Get-NetIPAddress -InterfaceAlias %s -AddressFamily IPv4 "
                           "-ErrorAction SilentlyContinue | ForEach-Object { $_.IPAddress }) | "
                           "ConvertTo-Json -Compress" % _q(name)))
    return [str(x) for x in _as_list(_json(out)) if x]


def read_power(name: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """NIC power management (WakeOnMagicPacket etc.) or (None, reason)."""
    rc, out, err = _run(_psq(
        "Get-NetAdapterPowerManagement -Name %s | ForEach-Object { [pscustomobject]@{"
        "WakeOnMagicPacket=[string]$_.WakeOnMagicPacket;WakeOnPattern=[string]$_.WakeOnPattern;"
        "AllowComputerToTurnOffDevice=[string]$_.AllowComputerToTurnOffDevice} } | "
        "ConvertTo-Json -Compress" % _q(name)))
    data = _json(out)
    if rc != 0 or not isinstance(data, dict):
        return None, (_oneline(err) or "no power-management data (rc=%s)" % rc)
    return data, None


def read_wake_armed() -> Tuple[Optional[List[str]], Optional[str]]:
    """Device names that may wake the PC, from ``powercfg /devicequery wake_armed``."""
    rc, out, err = _run([winpaths.system_exe("powercfg.exe"), "/devicequery", "wake_armed"])
    if rc != 0:
        return None, (_oneline(err) or _oneline(out) or "powercfg failed (rc=%s)" % rc)
    names = [ln.strip() for ln in out.splitlines() if ln.strip() and ln.strip().upper() != "NONE"]
    return names, None


FIREWALL_PS = (
    "$ErrorActionPreference='Stop'; "
    "$rules=@{}; Get-NetFirewallRule -PolicyStore ActiveStore -Direction Inbound -Action Allow -Enabled True | "
    "ForEach-Object { $rules[[string]$_.InstanceID]=$_ }; "
    "$port=@{}; Get-NetFirewallPortFilter -PolicyStore ActiveStore -All | ForEach-Object { $port[[string]$_.InstanceID]=$_ }; "
    "$addr=@{}; Get-NetFirewallAddressFilter -PolicyStore ActiveStore -All | ForEach-Object { $addr[[string]$_.InstanceID]=$_ }; "
    "$app=@{}; Get-NetFirewallApplicationFilter -PolicyStore ActiveStore -All | ForEach-Object { $app[[string]$_.InstanceID]=$_ }; "
    "$svc=@{}; Get-NetFirewallServiceFilter -PolicyStore ActiveStore -All | ForEach-Object { $svc[[string]$_.InstanceID]=$_ }; "
    "$ifc=@{}; Get-NetFirewallInterfaceFilter -PolicyStore ActiveStore -All | ForEach-Object { $ifc[[string]$_.InstanceID]=$_ }; "
    "$list=@($rules.Keys | ForEach-Object { $r=$rules[$_]; [pscustomobject]@{Name=[string]$r.Name;"
    "Display=[string]$r.DisplayName;Profile=[string]$r.Profile;Owner=[string]$r.Owner;"
    "Package=[string]$app[$_].Package;"
    "Protocol=[string]$port[$_].Protocol;LocalPort=(@($port[$_].LocalPort) -join ',');"
    "Remote=(@($addr[$_].RemoteAddress) -join ',');LocalAddress=(@($addr[$_].LocalAddress) -join ',');Program=[string]$app[$_].Program;"
    "Service=[string]$svc[$_].Service;Interface=(@($ifc[$_].InterfaceAlias) -join ',');"
    "HasPort=($null -ne $port[$_]);HasApp=($null -ne $app[$_]);HasSvc=($null -ne $svc[$_])} }); "
    "$profiles=@(Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object { [pscustomobject]@{"
    "Name=[string]$_.Name;Enabled=[string]$_.Enabled;DefaultInboundAction=[string]$_.DefaultInboundAction} }); "
    "[pscustomobject]@{Rules=$list;Profiles=$profiles} | ConvertTo-Json -Compress -Depth 4")

YES, NO = "yes", "no"


def port_covers(spec: str, port: int = RDP_PORT) -> bool:
    """True when a LocalPort filter value (``Any``, ``3389``, ``3000-4000``, a comma list of those) includes ``port``.
    Keywords such as ``RPC`` or ``IPHTTPSIn`` do not cover a numbered port."""
    for tok in (t.strip() for t in (spec or "").split(",")):
        if not tok:
            continue
        if tok.lower() == "any":
            return True
        m = re.fullmatch(r"(\d{1,5})(?:\s*-\s*(\d{1,5}))?", tok)
        if m and int(m.group(1)) <= port <= int(m.group(2) or m.group(1)):
            return True
    return False


def _is_any(v: str) -> bool:
    return (v or "").strip().lower() in ("", "any", "*")


def reach(rule: Dict[str, Any]) -> str:
    """Can this enabled inbound allow rule let a connection to port 3389 (TCP or UDP) in from outside?

    Returns ``"yes"`` (certainly), ``"no"`` or ``UNKNOWN`` (its filters could not be matched up). Only rules that
    can actually reach Remote Desktop count: not owner-scoped (Owner SID set: Store/Start/Windows Security apps),
    not package (AppContainer) rules, Program Any or svchost (Program System cannot reach the svchost/TermService listener), Service Any or TermService, protocol
    TCP/UDP/Any, LocalAddress not only Tailscale addresses (Tailscale's own ``Tailscale-In``), and LocalPort listing 3389 (exact, range, list) or Any when both Program and Service are Any.
    A rule with no port filter in the data is ``unknown`` unless an earlier test already excludes it.
    """
    if not _is_any(rule.get("Owner", "")):
        return NO
    if not _is_any(rule.get("Package", "")):
        return NO
    prog = (rule.get("Program") or "Any").strip().lower()
    svc = (rule.get("Service") or "Any").strip().lower()
    base = prog.replace("/", "\\").rsplit("\\", 1)[-1]
    if not (_is_any(prog) or base == "svchost.exe"):
        return NO
    if is_tailscale_only(rule.get("LocalAddress") or ""):
        return NO   # only reachable on a Tailscale address of this PC
    if not (_is_any(svc) or svc == "termservice"):
        return NO
    if rule.get("HasPort") is False:
        return UNKNOWN
    proto = (rule.get("Protocol") or "Any").strip().lower()
    if proto not in ("tcp", "udp", "any", "6", "17"):
        return NO
    ports = rule.get("LocalPort") or "Any"
    if not port_covers(ports):
        return NO
    return YES


def reaches_rdp(rule: Dict[str, Any]) -> bool:
    """True when :func:`reach` is ``yes`` (certain)."""
    return reach(rule) == YES


class FirewallUnreadable(Exception):
    """The firewall rules could not be read; ``denied`` is True for an access-denied failure."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        low = why.lower()
        self.denied = "access is denied" in low or "access denied" in low or "permissiondenied" in low


def profile_problems(profiles: List[Dict[str, Any]]) -> List[str]:
    """One message per firewall profile (ActiveStore) that is off or allows inbound connections by default.
    ``NotConfigured`` means the Windows default (on, inbound blocked) and is fine."""
    out = []
    for p in profiles:
        name = str(p.get("Name") or "?")
        en = str(p.get("Enabled") or "").strip().lower()
        act = str(p.get("DefaultInboundAction") or "").strip().lower()
        if en == "false" or act == "allow":
            out.append("the %s firewall profile is %s; fix it with: Set-NetFirewallProfile -Profile %s -Enabled True "
                       "-DefaultInboundAction Block"
                       % (name, "off" if en == "false" else "set to allow inbound connections", name))
    return out


def read_firewall_full() -> Tuple[Optional[List[Dict[str, Any]]], Optional[List[Dict[str, Any]]], Optional[str]]:
    """(rules, profiles, None) or (None, None, reason). See :func:`read_firewall` for the rules; ``profiles`` is
    the list of {Name, Enabled, DefaultInboundAction} of the ActiveStore (an empty list is an unreadable read)."""
    rc, out, err = _run(_psq(FIREWALL_PS))
    if rc != 0:
        return None, None, (_oneline(err) or "firewall query failed (rc=%s)" % rc)
    data = _json(out)
    if not isinstance(data, dict) or "Rules" not in data:
        return None, None, "firewall query returned unreadable output"
    profiles = [p for p in _as_list(data.get("Profiles")) if isinstance(p, dict)]
    if not profiles:
        return None, None, "firewall query returned no firewall profiles"
    rules = []
    for r in _as_list(data.get("Rules")):
        if isinstance(r, dict):
            r["Reach"] = reach(r)
            if r["Reach"] != NO:
                rules.append(r)
    return rules, profiles, None


def read_firewall() -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """Every enabled inbound allow rule that can (``Reach`` = yes) or maybe can (``Reach`` = unknown) let 3389 in.

    Each rule: Name, Display, Profile, Owner, Protocol, LocalPort, Remote, Program, Service, Interface, Reach.
    Returns (None, reason) when the rules cannot be read (any failed query counts: nothing is guessed)."""
    rules, _profiles, why = read_firewall_full()
    return rules, why


def read_tailscale_adapter() -> Optional[bool]:
    """True when the Windows adapter that Tailscale creates exists, False when it does not, None when unreadable."""
    rc, out, _ = _run(_psq("@(Get-NetAdapter -Name %s -ErrorAction SilentlyContinue | ForEach-Object { "
                           "[string]$_.Name }) | ConvertTo-Json -Compress" % _q(TAILSCALE_ALIAS)))
    if rc != 0:
        return None
    return bool(_as_list(_json(out)))


def read_tailscale() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(ip, dns name, problem). ip is None when Tailscale is missing or down."""
    exe = winpaths.tailscale_exe()
    rc, out, err = _run([exe, "ip", "-4"])
    if rc == 127:
        return None, None, "not installed"
    ip = next((ln.strip() for ln in out.splitlines() if ln.strip().startswith("100.")), None)
    if rc != 0 or not ip:
        return None, None, (err.strip() or out.strip() or "not connected")
    name = None
    rc2, out2, _ = _run([exe, "status", "--json"])
    d = _json(out2)
    if rc2 == 0 and isinstance(d, dict):
        name = (d.get("Self") or {}).get("DNSName", "").rstrip(".") or None
    return ip, name, None


def vswhere_path() -> str:
    """Location of vswhere.exe (from Windows' Program Files (x86) folder, not from the environment)."""
    return winpaths.vswhere_exe()


def find_devenv() -> Optional[str]:
    """Path of the latest devenv.exe via vswhere; only an absolute devenv.exe under Program Files is accepted."""
    rc, out, _ = _run([vswhere_path(), "-latest", "-property", "productPath"])
    line = out.strip().splitlines()[0].strip() if out.strip() else ""
    if rc != 0 or not line or not line.lower().endswith("devenv.exe") or not winpaths.in_program_files(line):
        return None
    return line


def find_code() -> Optional[str]:
    """Absolute path of VS Code's code.cmd in a standard install location, else None (never a bare ``code``).
    The per-user install is user-writable but it starts at the user's own sign-in, not elevated."""
    for p in winpaths.vscode_candidates(os.environ.get("LOCALAPPDATA")):
        if os.path.isfile(p):
            return p
    return None


def _in_tailscale(part: str) -> bool:
    """True when one address entry (address, CIDR, mask form or ``a-b`` range) lies inside 100.64.0.0/10 or the
    Tailscale IPv6 range fd7a:115c:a1e0::/48."""
    nets = [ipaddress.ip_network(TAILSCALE_RANGE), ipaddress.ip_network(TAILSCALE_V6)]
    part = part.strip()
    try:
        if "-" in part:
            lo, hi = (ipaddress.ip_address(x.strip()) for x in part.split("-", 1))
            return any(lo in n and hi in n for n in nets)
        if "/" in part:
            net = ipaddress.ip_network(part, strict=False)
            return any(net.version == n.version and net.subnet_of(n) for n in nets)
        a = ipaddress.ip_address(part)
        return any(a in n for n in nets)
    except ValueError:
        return False   # Any, LocalSubnet, Internet, IPv6 ... : not provably inside the Tailscale range


def is_tailscale_only(remote: str) -> bool:
    """True when a rule's remote address list lies entirely inside the Tailscale range."""
    parts = [p.strip() for p in remote.split(",") if p.strip()]
    return bool(parts) and all(_in_tailscale(p) for p in parts)


def has_tailscale_interface(rule: Dict[str, str]) -> bool:
    """True when a rule is bound to the Tailscale network adapter."""
    ifs = [i.strip().lower() for i in (rule.get("Interface") or "").split(",") if i.strip()]
    return bool(ifs) and all(i == TAILSCALE_ALIAS.lower() for i in ifs)


def _has_public(profile: str) -> bool:
    p = profile.lower()
    return "public" in p or "any" in p or "all" in p


# --------------------------------------------------------------------------- doctor

def _chk(cid: str, status: str, what: str, fix: Optional[str] = None) -> Dict[str, Any]:
    return {"id": cid, "status": status, "what": what, "fix": fix}


def _rule_label(r: Dict[str, str]) -> str:
    return "%s (%s %s)" % (r.get("Display") or r.get("Name", "?"), r.get("Protocol") or "Any",
                           r.get("LocalPort") or "Any")


def _firewall_check(elev: str) -> Dict[str, Any]:
    """The firewall check: every enabled inbound allow rule that can reach 3389 (TCP or UDP) except ours."""
    rules, profiles, fwhy = read_firewall_full()
    if rules is None:
        if FirewallUnreadable(fwhy or "").denied:   # only a denied read needs the elevated prompt
            return _chk("firewall", "warn", "firewall not checked (needs an administrator prompt): " + (fwhy or ""),
                        "run in an elevated prompt: " + _elev_hint(["doctor"]))
        return _chk("firewall", "warn", "could not read firewall rules: " + (fwhy or ""),
                    "run doctor again; if it persists, check PowerShell works")
    pprob = profile_problems(profiles or [])
    if pprob:
        return _chk("firewall", "FAIL", "; ".join(pprob), "run in an elevated prompt: " + pprob[0].split("with: ", 1)[1])
    ours = [r for r in rules if r.get("Name") == RULE_NAME]
    others = [r for r in rules if r.get("Name") != RULE_NAME and r.get("Reach") != UNKNOWN]
    maybe = [r for r in rules if r.get("Name") != RULE_NAME and r.get("Reach") == UNKNOWN]
    # a rule bound to the Tailscale adapter cannot be reached from anywhere else
    outside = [r for r in others if not is_tailscale_only(r.get("Remote", "")) and not has_tailscale_interface(r)]
    bad = [r for r in outside if _has_public(r.get("Profile", ""))]
    lan = [r for r in outside if r not in bad]   # Domain/Private only: judged the same way, but setup cannot trim them
    mine_open = [r for r in ours if not is_tailscale_only(r.get("Remote", ""))]
    if bad or mine_open:
        return _chk("firewall", "FAIL", "rule(s) let RDP (3389) in on the Public profile from anywhere: "
                    + ", ".join(_rule_label(r) for r in bad + mine_open),
                    "setup turns the stock Remote Desktop rules off and recreates ours (%s); "
                    "disable any other listed rule yourself" % elev)
    if not ours:
        return _chk("firewall", "warn", 'rule "%s" not present' % RULE_DISPLAY, "setup adds it (%s)" % elev)
    if not all(has_tailscale_interface(r) for r in ours):
        return _chk("firewall", "warn", 'rule "%s" is not bound to the %s network adapter'
                    % (RULE_DISPLAY, TAILSCALE_ALIAS), "setup recreates it with the binding (%s)" % elev)
    if lan:
        return _chk("firewall", "FAIL", "RDP (3389) is also allowed from outside the Tailscale range by: "
                    + ", ".join(_rule_label(r) for r in lan),
                    "disable or limit those rules (Disable-NetFirewallRule / Set-NetFirewallRule -RemoteAddress %s); "
                    "setup will not turn Remote Desktop on while they exist" % TAILSCALE_RANGE)
    if maybe:
        names = ", ".join(r.get("Display") or r.get("Name", "?") for r in maybe[:5])
        return _chk("firewall", "warn", "%d rule(s) could not be checked for port 3389 (some filters missing): %s%s"
                    % (len(maybe), names, ", ..." if len(maybe) > 5 else ""),
                    "run doctor from an elevated prompt: " + _elev_hint(["doctor"]))
    return _chk("firewall", "ok", "RDP only reachable from the Tailscale range")


def run_doctor(checkin_mode: bool = False) -> Dict[str, Any]:
    """Run all read-only checks. Returns the report dict (also the --json shape)."""
    checks: List[Dict[str, Any]] = []
    info: Dict[str, Any] = {"adapter": None, "mac": None, "lan_ip": None,
                            "tailscale_ip": None, "tailscale_name": None}
    admin = _is_admin()
    elev = "python -m vobank_wake setup"

    adapters, why = read_adapters()
    nic, wifi = pick_nic(adapters)
    if why:
        checks.append(_chk("nic", "warn", "could not read network adapters: " + why,
                           "run doctor again; if it persists, check PowerShell works"))
    elif nic is None:
        checks.append(_chk("nic", "FAIL", "no wired network adapter found",
                           "plug in an Ethernet cable / use a PC with a LAN port (Wi-Fi rarely wakes)"))
    else:
        info["adapter"] = nic["Name"]
        info["mac"] = (nic.get("Mac") or "").replace("-", ":").lower() or None
        ips = read_ips(nic["Name"])
        info["lan_ip"] = ips[0] if ips else None
        up = (nic.get("Status") or "").lower() == "up"
        if wifi:
            checks.append(_chk("nic", "warn", "only a Wi-Fi adapter found (%s); wake over Wi-Fi rarely works"
                               % nic["Name"], "connect the PC with an Ethernet cable"))
        elif not up:
            checks.append(_chk("nic", "warn", "wired adapter %s is %s (MAC %s)"
                               % (nic["Name"], nic.get("Status"), info["mac"]),
                               "connect the Ethernet cable"))
        else:
            checks.append(_chk("nic", "ok", "wired adapter %s, MAC %s, IP %s"
                               % (nic["Name"], info["mac"], info["lan_ip"] or "unknown")))

    if nic is not None and not why:
        pm, pwhy = read_power(nic["Name"])
        if pm is None:
            checks.append(_chk("wake_magic", "warn", "could not read the NIC wake setting: %s" % pwhy,
                               "run doctor from an elevated prompt or check the driver"))
        else:
            val = pm.get("WakeOnMagicPacket", "")
            if val.lower() == "enabled":
                checks.append(_chk("wake_magic", "ok", "NIC wakes on magic packet"))
            elif val.lower() in ("unsupported", ""):
                checks.append(_chk("wake_magic", "FAIL", "the NIC driver does not offer wake on magic packet (%s)"
                                   % (val or "no value"), "install the manufacturer LAN driver"))
            else:
                checks.append(_chk("wake_magic", "FAIL", "NIC wake on magic packet is %s" % val,
                                   "setup enables it (%s)" % elev))
        armed, awhy = read_wake_armed()
        if armed is None:
            checks.append(_chk("wake_device", "warn", "could not read the wake-armed list: %s" % awhy,
                               "run: powercfg /devicequery wake_armed"))
        elif any(nic.get("Description", "").lower() == a.lower() for a in armed):
            checks.append(_chk("wake_device", "ok", "device is allowed to wake the computer"))
        else:
            checks.append(_chk("wake_device", "FAIL", "device is not allowed to wake the computer",
                               'powercfg /deviceenablewake "%s" (setup does it)' % nic.get("Description")))
    else:
        checks.append(_chk("wake_magic", "warn", "wake setting not checked (no usable wired adapter)"))
        checks.append(_chk("wake_device", "warn", "wake-armed not checked (no usable wired adapter)"))

    def reg(hive: str, path: str, name: str) -> Tuple[Any, Optional[str]]:
        try:
            return REG.get(hive, path, name), None
        except Exception as e:  # PermissionError etc.
            return None, "%s: %s" % (type(e).__name__, e)

    v, rw = reg("HKLM", POWER_KEY, "HiberbootEnabled")
    if rw:
        checks.append(_chk("fast_startup", "warn", "could not read fast startup: " + rw))
    elif v == 0:
        checks.append(_chk("fast_startup", "ok", "fast startup is off"))
    else:
        checks.append(_chk("fast_startup", "FAIL", "fast startup is on (the NIC may stay unarmed after shutdown)",
                           "setup turns it off (%s)" % elev))

    deny, w1 = reg("HKLM", TS_KEY, "fDenyTSConnections")
    nla, w2 = reg("HKLM", RDP_TCP_KEY, "UserAuthentication")
    edition, _ = reg("HKLM", NT_KEY, "EditionID")
    if isinstance(edition, str) and edition.lower().startswith("core"):
        checks.append(_chk("rdp", "FAIL", "Windows Home cannot host Remote Desktop", "upgrade to Windows Pro"))
    elif w1:
        checks.append(_chk("rdp", "warn", "could not read Remote Desktop setting: " + w1))
    elif deny == 0:
        checks.append(_chk("rdp", "ok", "Remote Desktop is on"))
    else:
        checks.append(_chk("rdp", "FAIL", "Remote Desktop is off", "setup turns it on (%s)" % elev))
    if w2:
        checks.append(_chk("nla", "warn", "could not read NLA setting: " + w2))
    elif nla == 1:
        checks.append(_chk("nla", "ok", "Network Level Authentication is on"))
    else:
        checks.append(_chk("nla", "FAIL", "Network Level Authentication is off", "setup turns it on (%s)" % elev))

    checks.append(_firewall_check(elev))

    ip, name, twhy = read_tailscale()
    info["tailscale_ip"], info["tailscale_name"] = ip, name
    if ip:
        checks.append(_chk("tailscale", "ok", "Tailscale up: %s%s" % (ip, " (%s)" % name if name else "")))
    elif twhy == "not installed":
        checks.append(_chk("tailscale", "FAIL", "Tailscale is not installed", "install it from tailscale.com/download"))
    else:
        checks.append(_chk("tailscale", "FAIL", "Tailscale is not connected: " + (twhy or ""),
                           "start Tailscale and sign in"))

    run, rw3 = reg("HKCU", RUN_KEY, RUN_VALUE)
    if rw3:
        checks.append(_chk("logon_entry", "warn", "could not read the logon entry: " + rw3))
    elif run:
        checks.append(_chk("logon_entry", "ok", "logon entry opens: %s" % run))
    else:
        checks.append(_chk("logon_entry", "warn", "no logon entry that opens Visual Studio with the project",
                           "setup --project <folder> adds it"))

    # check-in mode (Sleep + task, no device at home): shown when it is set up, or always with --checkin
    checks.extend(checkin.doctor_checks(_run, force=checkin_mode))

    return {"windows": True, "admin": admin, "checks": checks, "info": info, "bios": list(BIOS_STEPS)}


def print_doctor(rep: Dict[str, Any]) -> None:
    """Human output: one line per check, fix line, info, BIOS block."""
    for c in rep["checks"]:
        print("%-4s  %s" % (c["status"], c["what"]))
        if c["fix"] and c["status"] != "ok":
            print("      fix: %s" % c["fix"])
    i = rep["info"]
    print("\ninfo:")
    print("  wired NIC MAC (for the router / relay): %s" % (i["mac"] or "unknown"))
    print("  LAN IP: %s" % (i["lan_ip"] or "unknown"))
    print("  Tailscale: %s" % ((i["tailscale_ip"] or "none") + (" (%s)" % i["tailscale_name"] if i["tailscale_name"] else "")))
    print("  running as administrator: %s" % ("yes" if rep["admin"] else "no (read-only checks only)"))
    print("\nmanual BIOS/UEFI steps (cannot be read from Windows):")
    for s in rep["bios"]:
        print("  - " + s)


def cmd_doctor(argv: List[str]) -> int:
    """``doctor [--json]``."""
    ap = argparse.ArgumentParser(prog="vobank_wake doctor")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--checkin", action="store_true", help="also check Sleep + check-in mode (no device at home)")
    ap.add_argument("--for-user", help=argparse.SUPPRESS)   # carried by the elevated command; not used here
    a = ap.parse_args(argv)
    if not _is_windows():
        msg = "The PC side of vobank-wake is Windows-only; run doctor on the Windows PC."
        if a.json:
            print(json.dumps({"windows": False, "message": msg}))
        else:
            print(msg)
        return 0
    rep = run_doctor(a.checkin)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print_doctor(rep)
    return 1 if any(c["status"] == "FAIL" for c in rep["checks"]) else 0


# --------------------------------------------------------------------------- setup

def solution_target(project: str) -> str:
    """A .sln inside the folder if there is exactly one, else the folder (or the given file)."""
    if os.path.isfile(project):
        return project
    slns = sorted(glob.glob(os.path.join(project, "*.sln")))
    return slns[0] if len(slns) == 1 else project


def _reg_op(hive: str, path: str, name: str, value: Any) -> Dict[str, Any]:
    return {"kind": "reg", "hive": hive, "path": path, "name": name, "value": value}


def _cmd_op(argv: List[str]) -> Dict[str, Any]:
    return {"kind": "cmd", "argv": argv}


def _describe(op: Dict[str, Any]) -> str:
    if op["kind"] == "cmd":
        return " ".join('"%s"' % a if " " in a else a for a in op["argv"])
    if op["value"] is None:
        return "delete %s\\%s value %s" % (op["hive"], op["path"], op["name"])
    return "set %s\\%s value %s = %r" % (op["hive"], op["path"], op["name"], op["value"])


def _exec(op: Dict[str, Any]) -> Optional[str]:
    """Execute one op; return an error text or None."""
    if op["kind"] == "cmd":
        rc, out, err = _run(op["argv"])
        return None if rc == 0 else "rc=%s %s" % (rc, (err or out).strip())
    try:
        if op["value"] is None:
            REG.delete(op["hive"], op["path"], op["name"])
        else:
            REG.set(op["hive"], op["path"], op["name"], op["value"])
    except Exception as e:
        return "%s: %s" % (type(e).__name__, e)
    return None


class SetupError(Exception):
    """setup/undo must stop (nothing has been changed)."""


def _reg_state(hive: str, path: str, name: str, kind: str = "dword") -> Tuple[Any, Optional[str]]:
    """Read a value for the plan: (value, None) where value is 0/1 (dword) or a str, or None when missing;
    (UNKNOWN, why) when it cannot be read or has a value we do not understand (such a setting is left alone)."""
    label = "%s\\%s %s" % (hive, path, name)
    try:
        v = REG.get(hive, path, name)
    except Exception as e:
        return UNKNOWN, "%s could not be read (%s: %s)" % (label, type(e).__name__, e)
    if v is None:
        return None, None
    if kind == "dword" and type(v) is int and v in (0, 1):
        return v, None
    if kind == "str" and isinstance(v, str) and v != UNKNOWN:
        return v, None
    return UNKNOWN, "%s has an unexpected value %r" % (label, v)


PROFILES = ("Domain", "Private", "Public", "Any")
RULE_NAME_RE = re.compile(r"RemoteDesktop-[A-Za-z0-9._-]{1,100}")
# exactly what setup writes: "<program>" "<target>", the program being a path to .exe/.cmd/.bat/.com (Visual Studio,
# Code.exe, VS Code's code.cmd) or the bare command name code (older versions wrote it; still accepted so undo can restore it)
RUN_VALUE_RE = re.compile(r'"(?:[^"\r\n]{1,500}\.(?:exe|cmd|bat|com)|code)"(?: "[^"\r\n]{1,500}"){0,4}', re.I)


def _valid_profile(v: Any) -> bool:
    if not isinstance(v, str) or not v:
        return False
    parts = v.split(",")
    return all(p in PROFILES for p in parts) and len(set(parts)) == len(parts)


def _clean_name(v: Any) -> bool:
    return isinstance(v, str) and 0 < len(v) <= 300 and not any(ord(c) < 32 or c == "\x7f" for c in v)


def _current_user() -> str:
    """The account this process runs as, ``DOMAIN\\user`` (the elevated account when elevated)."""
    user = os.environ.get("USERNAME") or getpass.getuser()
    dom = os.environ.get("USERDOMAIN")
    return "%s\\%s" % (dom, user) if dom else user


def _plan_logon(project: str, editor: str, steps: List[Dict[str, Any]], warns: List[str]) -> None:
    """The sign-in (HKCU Run) step. A value equal to what setup would write is ours from an earlier run (recorded
    as 'did not exist', so undo deletes it); a value that does not pass the allowlist is recorded as unknown and
    left alone, so it never makes a later setup refuse."""
    target = solution_target(project)
    if editor == "code":
        code = find_code()
        if not code:
            warns.append("VS Code not found in a standard location; logon entry skipped (try --editor vs)")
            return
        cmdline = '"%s" "%s"' % (code, project)
    else:
        devenv = find_devenv()
        if not devenv:
            warns.append("Visual Studio not found by vswhere; logon entry skipped (try --editor code)")
            return
        cmdline = '"%s" "%s"' % (devenv, target)
    cur, cwhy = _reg_state("HKCU", RUN_KEY, RUN_VALUE, "str")
    if cur == UNKNOWN:
        warns.append("%s; left unchanged" % cwhy)
        steps.append({"id": "run_entry", "title": "unknown: run_entry", "old": {"value": UNKNOWN}, "ops": []})
    elif cur == cmdline:
        steps.append({"id": "run_entry", "title": "logon entry already set",
                      "old": {"value": None, "wrote": cmdline}, "ops": []})
    elif cur is not None and not RUN_VALUE_RE.fullmatch(cur):
        warns.append("the existing logon entry %s is not of a form this tool can restore; left unchanged" % RUN_VALUE)
        steps.append({"id": "run_entry", "title": "unknown: run_entry", "old": {"value": UNKNOWN}, "ops": []})
    else:
        steps.append({"id": "run_entry", "title": "logon entry %s -> %s" % (RUN_VALUE, cmdline),
                      "old": {"value": cur, "wrote": cmdline},
                      "ops": [_reg_op("HKCU", RUN_KEY, RUN_VALUE, cmdline)]})


def build_plan(project: Optional[str], editor: str, strict: bool = True,
               invoker: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Read the current state and build the steps still needed.

    Each step: ``{id, title, old, ops}``; steps already in the wanted state are left out, so the plan is
    idempotent.  A setting that cannot be read is NEVER changed: it is reported and recorded as unknown (a step
    with no ops).  Without a ``Tailscale`` network adapter the Remote Desktop and firewall steps are refused.
    With ``strict`` an unreadable firewall raises SetupError (fail closed).  Returns (steps, warnings).
    """
    steps: List[Dict[str, Any]] = []
    warns: List[str] = []

    def unknown(sid: str, old: Dict[str, Any], why: str) -> None:
        warns.append("%s; left unchanged" % why)
        steps.append({"id": sid, "title": "unknown: " + sid, "old": old, "ops": []})

    adapters, why = read_adapters()
    nic, wifi = pick_nic(adapters)
    if nic is None:
        warns.append("no network adapter found (%s); skipping the wake steps" % (why or "none physical"))
    else:
        if wifi:
            warns.append("no wired adapter found; using Wi-Fi adapter %s (wake over Wi-Fi rarely works)" % nic["Name"])
        name, desc = nic["Name"], nic.get("Description", "")
        pm, pwhy = read_power(name)
        val = str((pm or {}).get("WakeOnMagicPacket", ""))
        if pm is None:
            unknown("wake_magic", {"adapters": {name: UNKNOWN}},
                    "could not read the wake setting of %s (%s)" % (name, pwhy))
        elif val.lower() == "enabled":
            pass
        elif val.lower() == "disabled":
            steps.append({
                "id": "wake_magic", "title": "wake on magic packet on adapter %s" % name,
                "old": {"adapters": {name: "Disabled"}},
                "ops": [_cmd_op(_ps("Set-NetAdapterPowerManagement -Name %s -WakeOnMagicPacket Enabled" % _q(name)))]})
        else:
            unknown("wake_magic", {"adapters": {name: UNKNOWN}},
                    "the wake on magic packet value of %s is %r (the driver may not offer it)" % (name, val))
        armed, awhy = read_wake_armed()
        if armed is None:
            unknown("wake_device", {"devices": {desc: UNKNOWN}},
                    "could not read the wake-armed list (%s)" % awhy)
        elif not any(desc.lower() == a.lower() for a in armed):
            steps.append({
                "id": "wake_device", "title": "allow %s to wake the computer" % desc,
                "old": {"devices": {desc: False}},
                "ops": [_cmd_op([winpaths.system_exe("powercfg.exe"), "/deviceenablewake", desc])]})

    hb, hbwhy = _reg_state("HKLM", POWER_KEY, "HiberbootEnabled")
    if hb == UNKNOWN:
        unknown("fast_startup", {"HiberbootEnabled": UNKNOWN}, hbwhy or "")
    elif hb != 0:
        steps.append({"id": "fast_startup", "title": "turn fast startup off",
                      "old": {"HiberbootEnabled": hb},
                      "ops": [_reg_op("HKLM", POWER_KEY, "HiberbootEnabled", 0)]})

    ts_adapter = read_tailscale_adapter()
    if ts_adapter is not True:
        warns.append(REFUSED + "Remote Desktop and firewall steps skipped: " + (
            "there is no network adapter named '%s'. Install Tailscale first (tailscale.com/download), sign in, "
            "then run setup again" % TAILSCALE_ALIAS if ts_adapter is False else
            "could not check for the '%s' network adapter; install Tailscale first and try again" % TAILSCALE_ALIAS))
    else:
        nref = sum(w.startswith(REFUSED) for w in warns)
        blockers = _plan_firewall(steps, warns, strict)
        profile_refused = sum(w.startswith(REFUSED) for w in warns) > nref
        deny, dwhy = _reg_state("HKLM", TS_KEY, "fDenyTSConnections")
        nla, nwhy = _reg_state("HKLM", RDP_TCP_KEY, "UserAuthentication")
        ops = []
        for val_, why_ in ((deny, dwhy), (nla, nwhy)):
            if val_ == UNKNOWN:
                warns.append("%s; left unchanged" % why_)
        if deny != UNKNOWN and deny != 0:
            ops.append(_reg_op("HKLM", TS_KEY, "fDenyTSConnections", 0))
        if nla != UNKNOWN and nla != 1:
            ops.append(_reg_op("HKLM", RDP_TCP_KEY, "UserAuthentication", 1))
        if blockers is None:
            warns.append("Remote Desktop: decided after the firewall check (needs an administrator prompt)")
        elif profile_refused:
            pass   # the refusal naming the firewall profile has been added by _plan_firewall
        elif blockers:
            lines = ["  %s\n    disable: Disable-NetFirewallRule -Name %s\n    or limit: Set-NetFirewallRule -Name %s "
                     "-RemoteAddress %s" % (_rule_label(r), _q(r.get("Name", "")), _q(r.get("Name", "")),
                                            TAILSCALE_RANGE) for r in blockers]
            if deny == 0:
                head = ("Remote Desktop is ON and these rules let it in from outside Tailscale: disable or narrow "
                        "them (an elevated PowerShell), then run setup again:\n")
            else:
                head = ("Remote Desktop is not turned on: another firewall rule can let port 3389 in from outside "
                        "Tailscale. Disable or limit each of these rules (an elevated PowerShell), then run setup "
                        "again:\n")
            warns.append(REFUSED + head + "\n".join(lines)
                         + "\n  (a rule from Group Policy must be changed in the policy)")
        elif ops or UNKNOWN in (deny, nla):
            steps.append({"id": "rdp", "title": "turn Remote Desktop on with NLA",
                          "old": {"fDenyTSConnections": deny, "UserAuthentication": nla}, "ops": ops})

    if project:
        me = _current_user()
        if invoker and invoker.lower() != me.lower():
            warns.append(REFUSED + "the sign-in entry would be written for the elevated account %s, but setup was "
                         "started by %s (--for-user); it is skipped. Run `python -m vobank_wake setup --logon-only "
                         "--project <folder>` WITHOUT elevation, as %s" % (me, invoker, invoker))
        else:
            warns.append("the sign-in entry is written for the account %s%s" % (
                me, "" if invoker else " (no --for-user given: assuming this is the account that should sign in)"))
            _plan_logon(project, editor, steps, warns)
    else:
        warns.append("no --project given; the logon entry is not set")
    return steps, warns


def _plan_firewall(steps: List[Dict[str, Any]], warns: List[str], strict: bool) -> Optional[List[Dict[str, Any]]]:
    """Firewall steps: our Tailscale-only rule (bound to the Tailscale adapter) and the enabled stock RDP
    rules turned off. Fails closed: an unreadable firewall stops setup (strict) instead of being treated as empty."""
    rules, profiles, fwhy = read_firewall_full()
    if rules is None:
        msg = "could not read the firewall rules (%s)" % fwhy
        if strict:
            raise SetupError(msg + "; setup stops without changing anything. Run it from an elevated prompt")
        warns.append(msg + "; the firewall steps are not shown in this dry run")
        return None   # unknown: the caller must not plan Remote Desktop
    pprob = profile_problems(profiles or [])
    if pprob:
        warns.append(REFUSED + "Remote Desktop is not turned on: " + "; ".join(pprob)
                     + " (run it in an elevated PowerShell, then run setup again)")
    if not any(r.get("Name") == RULE_NAME and is_tailscale_only(r.get("Remote", "")) and has_tailscale_interface(r)
               for r in rules):
        steps.append({
            "id": "fw_rule", "title": 'firewall rule "%s": TCP 3389 from %s on the %s adapter only'
                                      % (RULE_DISPLAY, TAILSCALE_RANGE, TAILSCALE_ALIAS),
            "old": {"name": RULE_NAME},
            "ops": [_cmd_op(_ps("$r = Get-NetFirewallRule -Name %s -ErrorAction SilentlyContinue; if ($r) { $r | Remove-NetFirewallRule -ErrorAction Stop }; exit 0" % _q(RULE_NAME))),
                    _cmd_op(_ps("New-NetFirewallRule -Name %s -DisplayName %s -Direction Inbound -Action Allow "
                                "-Protocol TCP -LocalPort 3389 -RemoteAddress %s -InterfaceAlias %s -Profile Any"
                                % (_q(RULE_NAME), _q(RULE_DISPLAY), TAILSCALE_RANGE, _q(TAILSCALE_ALIAS))))]})
    stock = [r for r in rules if r.get("Name", "").startswith("RemoteDesktop-")]
    entries: Dict[str, Any] = {}
    if stock:
        ops = []
        for r in stock:
            prof = r["Profile"].replace(" ", "")
            if not _valid_profile(prof) or not RULE_NAME_RE.fullmatch(r["Name"]):
                warns.append("firewall rule %s has an unexpected name or profile (%r); left unchanged"
                             % (r["Name"], r.get("Profile")))
                continue
            # our Tailscale-only rule replaces them: a stock rule left on any profile would let the LAN in
            entries[r["Name"]] = {"profile": prof, "enabled": True}
            ops.append(_cmd_op(_ps("Set-NetFirewallRule -Name %s -Enabled False" % _q(r["Name"]))))
        if entries:
            steps.append({"id": "fw_stock", "title": "stock Remote Desktop firewall rules (TCP and UDP): "
                                                     "disabled (the Tailscale-only rule replaces them)",
                          "old": {"rules": entries}, "ops": ops})
    # stock and third-party rules are judged the same way (reach); what blocks is whatever still reaches 3389 from
    # outside Tailscale once setup has disabled the enabled stock rules
    return [r for r in rules if r.get("Name") != RULE_NAME
            and r.get("Reach") == YES and not is_tailscale_only(r.get("Remote", ""))
            and not has_tailscale_interface(r)
            and r.get("Name") not in entries]


# Where the individual items of a step live in its record: a key holding {name: value}, or None when the keys of
# the step itself are the items (one registry value each).
ITEM_KEYS: Dict[str, Optional[str]] = {"wake_magic": "adapters", "wake_device": "devices", "fw_stock": "rules"}


def merge_step(sid: str, old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """Merge one step's recorded values per item (registry value, adapter, device, firewall rule): the first known
    value of an item wins; an ``unknown`` item is replaced by a later known one, never the other way round; items
    that are new are added."""
    out = copy.deepcopy(old)
    key = ITEM_KEYS.get(sid)
    dst = out.setdefault(key, {}) if key else out
    src = new.get(key, {}) if key else new
    for k, v in src.items():
        if k not in dst or (isinstance(dst[k], str) and dst[k] == UNKNOWN and v != UNKNOWN):
            dst[k] = copy.deepcopy(v)
    if sid == "run_entry" and new.get("wrote") is not None:
        dst["wrote"] = new["wrote"]   # the entry now holds the latest value written; the old value stays the first
    return out


def read_undo_record(hive: str = "HKLM") -> Optional[str]:
    """The raw undo record (a JSON string) from HKLM (administrators only can write there) or, for the logon-only
    path, from the user's own HKCU, or None when there is none. OSError if it cannot be read."""
    v = REG.get(hive, UNDO_KEY, UNDO_VALUE)
    if v is None:
        return None
    if not isinstance(v, str):
        raise OSError("%s is not a text value" % _undo_where(hive))
    return v


def save_undo(steps: List[Dict[str, Any]], hive: str = "HKLM") -> None:
    """Merge the old values of ``steps`` into the undo record per item (see :func:`merge_step`) and write it back
    as one REG_SZ JSON value, before anything is changed. An existing record that is not valid is never
    overwritten, and neither is a merged record that fails the undo validator: SetupError (setup is refused)."""
    doc: Dict[str, Any] = {"version": 1, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": {}}
    raw = read_undo_record(hive)
    if raw is not None:
        try:
            prev = json.loads(raw)
        except ValueError:
            prev = None
        top, per = validate_undo_steps(prev, None) if isinstance(prev, dict) else (["not a JSON object"], {})
        if top or per:
            raise SetupError("the existing undo record at %s is unreadable or invalid, so setup will not overwrite "
                             "it (it holds the original values). Run `undo` first, or remove it deliberately "
                             "with: reg delete \"%s\\%s\" /v %s" % (_undo_where(hive), hive, UNDO_KEY, UNDO_VALUE))
        doc = prev
    for s in steps:
        cur = doc["steps"].get(s["id"])
        doc["steps"][s["id"]] = copy.deepcopy(s["old"]) if cur is None else merge_step(s["id"], cur, s["old"])
    top, per = validate_undo_steps(doc, None)
    if top or per:
        raise SetupError("the undo record to be written would be invalid, so nothing is changed: "
                         + "; ".join(top + [e for errs in per.values() for e in errs]))
    REG.set(hive, UNDO_KEY, UNDO_VALUE, json.dumps(doc, indent=2))


def _winq(arg: str) -> str:
    """One argument for ``cmd``/CommandLineToArgvW inside double quotes: backslashes before the closing quote are
    doubled. Characters special to cmd (& | < > ^ ( ) and spaces) are safe inside the quotes."""
    if '"' in arg:
        raise SetupError('a path with a double quote (") cannot be put into a command line: %s' % arg)
    if "%" in arg or "\r" in arg or "\n" in arg or "\x00" in arg:
        raise SetupError("a path with %%, a line break or NUL cannot be put safely into an elevated command "
                         "line: %r" % arg)
    n = len(arg) - len(arg.rstrip("\\"))
    return '"' + arg + "\\" * n + '"'


def _elevated_command(args: List[str]) -> Tuple[str, str]:
    """(PowerShell line, cmd line) that run ``python -m vobank_wake <args>`` from an elevated prompt.

    An elevated cmd ignores -WorkingDirectory and starts in System32, so the command changes into the plugin folder
    itself: ``cd /d "<root>" && "<python>" "-E" ... ``. Every argument is double-quoted. The PowerShell line passes
    that text through ``Start-Process -ArgumentList '/d', '/v:off', '/k', '<text>'`` with every single-quote character doubled.
    ``cmd /d /v:off /k`` (no AutoRun, DelayedExpansion off) keeps the new window open so the output can be read.
    SetupError for a value with a double quote."""
    root = _package_root()
    if args and args[0] in ("doctor", "setup") and "--for-user" not in args:
        args = list(args) + ["--for-user", _current_user()]   # captured before elevation, by the caller
    if '"' in root or "%" in root:
        raise SetupError("the plugin folder path cannot be put into a command line: %s" % root)
    full = [sys.executable, "-E", "-s", "-m", "vobank_wake"] + list(args)
    cmdline = 'cd /d "%s" && %s' % (root, " ".join(_winq(a) for a in full))
    ps = "Start-Process -Verb RunAs -FilePath cmd.exe -ArgumentList '/d', '/v:off', '/k', %s" % _q(cmdline)
    return ps, cmdline


def _elev_hint(args: List[str]) -> str:
    try:
        return _elevated_command(args)[0]
    except SetupError as e:
        return "open an administrator prompt and run python -m vobank_wake %s (%s)" % (" ".join(args), e)


def _print_elevated(args: List[str], what: str) -> None:
    try:
        ps, manual = _elevated_command(args)
    except SetupError as e:
        print("%s needs an elevated (administrator) prompt, but the command cannot be printed safely: %s" % (what, e))
        return
    print('%s needs an elevated (administrator) prompt. Run this in PowerShell:\n  %s\nor, by hand, in a Command '
          'Prompt opened with "Run as administrator":\n  %s' % (what, ps, manual))


def _print_dry_run_elevated(a: argparse.Namespace) -> None:
    """After a non-admin dry run: the exact elevated command (no --yes), and where the full list is approved."""
    args = ["setup"] + (["--project", a.project] if a.project else []) + (["--editor", a.editor] if a.editor != "vs" else [])
    try:
        ps, manual = _elevated_command(args)
    except SetupError as e:
        print("the elevated command cannot be printed safely: %s" % e)
        return
    print('To apply, run this in PowerShell:\n  %s\nor, by hand, in a Command Prompt opened with "Run as '
          'administrator":\n  %s' % (ps, manual))
    print("The full list, including the firewall and Remote Desktop steps, is shown at the [y/N] prompt of that "
          "elevated run.")


def resolve_project(project: str) -> str:
    """Absolute path of --project, relative paths taken against the caller's folder (``VOBANK_WAKE_CWD`` set by the
    launchers, which change into the plugin folder). SetupError when it does not exist."""
    base = os.environ.get("VOBANK_WAKE_CWD") or os.getcwd()
    if not os.path.isabs(base) or not os.path.isdir(base):
        raise SetupError("VOBANK_WAKE_CWD is not an existing absolute folder: %s" % base)
    full = os.path.normpath(os.path.join(base, project))
    if not os.path.exists(full):
        raise SetupError("project path does not exist: %s" % full)
    return full


def _logon_where() -> str:
    return "HKCU\\%s value %s" % (UNDO_KEY, LOGON_UNDO_VALUE)


def validate_logon_undo(doc: Any) -> List[str]:
    """The HKCU record is writable by the user, so it is accepted only in the minimal form
    ``{"run_entry": {"value": <old Run value>, "wrote": <value setup wrote>}}`` (``wrote`` optional in records of
    older versions): any other key is refused."""
    if not isinstance(doc, dict) or set(doc) != {"run_entry"}:
        return ["the record must hold only a run_entry (found: %s)"
                % (", ".join(sorted(map(str, doc))) if isinstance(doc, dict) else "not an object")]
    st = doc["run_entry"]
    if not isinstance(st, dict) or set(st) not in ({"value"}, {"value", "wrote"}):
        return ["run_entry must hold only a value and the value written"]
    v = st["value"]
    if not (v is None or v == UNKNOWN or (isinstance(v, str) and RUN_VALUE_RE.fullmatch(v))):
        return ["run_entry: the old logon entry is not of the form \"program.exe\" [\"argument\" ...]"]
    w = st.get("wrote")
    if not (w is None or (isinstance(w, str) and RUN_VALUE_RE.fullmatch(w))):
        return ["run_entry: the logon entry written is not of the form \"program.exe\" [\"argument\" ...]"]
    return []


def build_logon_undo_ops(doc: Dict[str, Any]) -> Tuple[List[Tuple[str, Dict[str, Any]]], List[str]]:
    """Inverse operations for a VALIDATED logon-only record: the HKCU Run entry of this tool and nothing else."""
    return _run_entry_undo(doc["run_entry"]["value"], doc["run_entry"].get("wrote"))


def _run_entry_undo(old: Any, wrote: Optional[str]) -> Tuple[List[Tuple[str, Dict[str, Any]]], List[str]]:
    """Undo of the Run entry: restore ``old`` only while the entry still equals ``wrote``, the value THIS record's
    setup wrote (a record without it comes from an older version and restores as before). Anything else was
    changed by someone since (maybe the other record), so it is left alone with a warning."""
    if old == UNKNOWN:
        return [], ["skipped the logon entry: its old value was unknown (setup did not change it)"]
    if wrote is not None:
        try:
            cur = REG.get("HKCU", RUN_KEY, RUN_VALUE)
        except OSError as e:
            return [], ["skipped the logon entry: cannot read it (%s)" % e]
        if cur == old:
            return [], []   # a retry after a partial failure: this step is already done
        if cur != wrote:
            return [], ["left the logon entry %s as it is: it is no longer the value this record's setup wrote "
                        "(now: %s); another setup or undo changed it" % (RUN_VALUE, cur if cur is not None else "missing")]
    return [("remove/restore logon entry", _reg_op("HKCU", RUN_KEY, RUN_VALUE, old))], []


def save_logon_undo(old: Any, wrote: Optional[str] = None) -> None:
    """Write the minimal HKCU record before the Run entry is changed. An existing valid record keeps the first
    known old value; an invalid one is never overwritten (SetupError)."""
    raw = REG.get("HKCU", UNDO_KEY, LOGON_UNDO_VALUE)
    if raw is not None:
        try:
            prev = json.loads(raw) if isinstance(raw, str) else None
        except ValueError:
            prev = None
        if validate_logon_undo(prev):
            raise SetupError("the existing record at %s is invalid, so setup will not overwrite it; remove it "
                             "deliberately with: reg delete \"HKCU\\%s\" /v %s"
                             % (_logon_where(), UNDO_KEY, LOGON_UNDO_VALUE))
        if prev["run_entry"]["value"] != UNKNOWN:
            old = prev["run_entry"]["value"]   # the first known old value stays; wrote is always the latest
            wrote = wrote if wrote is not None else prev["run_entry"].get("wrote")
    rec = {"value": old}
    if wrote is not None:
        rec["wrote"] = wrote
    REG.set("HKCU", UNDO_KEY, LOGON_UNDO_VALUE, json.dumps({"run_entry": rec}))


def undo_logon_only(dry_run: bool) -> int:
    """``undo --logon-only``: reads ONLY the HKCU logon-undo value and touches ONLY the HKCU Run entry."""
    where = _logon_where()
    try:
        raw = REG.get("HKCU", UNDO_KEY, LOGON_UNDO_VALUE)
    except OSError as e:
        print("cannot read %s: %s" % (where, e))
        return 1
    if raw is None:
        print("nothing to undo: there is no record at %s." % where)
        return 0
    try:
        doc = json.loads(raw) if isinstance(raw, str) else None
    except ValueError as e:
        print("cannot read the record at %s: %s" % (where, e))
        return 1
    errs = validate_logon_undo(doc)
    if errs:
        print("refusing to undo: the record at %s is not one this tool wrote (nothing was changed):" % where)
        for e in errs:
            print("  - " + e)
        return 1
    ops, warns = build_logon_undo_ops(doc)
    for w in warns:
        print("warn: " + w)
    for title, op in ops:
        print("* " + title)
        print("    " + _describe(op))
        if not dry_run:
            err = _exec(op)
            if err:
                print("  FAIL: " + err)
                print("the step failed; the record is kept so you can retry.")
                return 1
    if dry_run:
        print("dry run: nothing was changed.")
        return 0
    try:
        REG.set("HKCU", UNDO_KEY, "logon-undo-done-" + time.strftime("%Y%m%d-%H%M%S"), raw)
        REG.delete("HKCU", UNDO_KEY, LOGON_UNDO_VALUE)
    except OSError as e:
        print("restored, but the record could not be moved aside: %s" % e)
        return 1
    print("undone.")
    return 0


def _setup_logon_only(a: argparse.Namespace) -> int:
    """``setup --logon-only --project P``: only the sign-in entry of the CURRENT account (HKCU Run, no administrator
    needed); its undo record goes to the user's own HKCU key SOFTWARE/Vobank/vobank-wake."""
    steps: List[Dict[str, Any]] = []
    warns = ["the sign-in entry is written for the account %s" % _current_user()]
    _plan_logon(a.project, a.editor, steps, warns)
    for w in warns:
        print("warn: " + w)
    todo = [s for s in steps if s["ops"]]
    if not todo:
        print("nothing to change.")
        return 0
    for s in todo:
        print("* " + s["title"])
        for op in s["ops"]:
            print("    " + _describe(op))
    if a.dry_run:
        print("dry run: nothing was changed.")
        return 0
    if not a.yes:
        try:
            ans = input("Apply this change? The old value is saved to %s [y/N] " % _logon_where())
        except EOFError:
            ans = ""
        if ans.strip().lower() not in ("y", "yes"):
            print("cancelled, nothing changed.")
            return 1
    try:
        save_logon_undo(todo[0]["old"]["value"], todo[0]["old"].get("wrote"))
    except (OSError, ValueError, SetupError) as e:
        print("error: cannot save the undo record, so nothing was changed: %s" % e)
        return 1
    err = _exec(todo[0]["ops"][0])
    if err:
        print("FAIL  %s: %s" % (todo[0]["title"], err))
        return 1
    print("done  %s" % todo[0]["title"])
    print("undo with: python -m vobank_wake undo --logon-only")
    return 0


def _firewall_still_open() -> Optional[str]:
    """Re-read the firewall (ActiveStore, so Group Policy copies count) after the local edits: a reason string when
    any rule can still let 3389 in from outside Tailscale (or the firewall cannot be read), else None."""
    rules, profiles, why = read_firewall_full()
    if rules is None:
        return "could not re-read the firewall (%s), Remote Desktop is not turned on" % why
    pprob = profile_problems(profiles or [])
    if pprob:
        return "; ".join(pprob) + "; Remote Desktop is not turned on"
    bad = [r for r in rules if r.get("Name") != RULE_NAME and r.get("Reach") == YES
           and not is_tailscale_only(r.get("Remote", "")) and not has_tailscale_interface(r)]
    if bad:
        return ("after the firewall changes, rule(s) can still let port 3389 in from outside Tailscale (a rule from "
                "Group Policy must be changed in the policy): " + "; ".join(_rule_label(r) for r in bad)
                + "; Remote Desktop is not turned on")
    return None


def cmd_setup(argv: List[str]) -> int:
    """``setup``: see module docstring."""
    ap = argparse.ArgumentParser(prog="vobank_wake setup")
    ap.add_argument("--project")
    ap.add_argument("--editor", choices=["vs", "code"], default="vs")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--logon-only", action="store_true")
    ap.add_argument("--for-user", help="the account that started setup (set by the printed elevated command)")
    a = ap.parse_args(argv)
    if not _is_windows():
        print("setup is Windows-only.")
        return 2
    if a.logon_only and not a.project:
        print("error: --logon-only needs --project")
        return 1
    if a.project:
        try:
            a.project = resolve_project(a.project)
        except SetupError as e:
            print("error: %s" % e)
            return 1
    if a.logon_only:
        return _setup_logon_only(a)
    if not a.dry_run and not _is_admin():
        args = ["setup"] + (["--yes"] if a.yes else []) + (["--project", a.project] if a.project else []) \
            + (["--editor", a.editor] if a.editor != "vs" else [])
        _print_elevated(args, "setup")
        return 2
    try:
        steps, warns = build_plan(a.project, a.editor, strict=not (a.dry_run and not _is_admin()),
                                  invoker=a.for_user or None)
    except SetupError as e:
        print("error: %s" % e)
        return 1
    for w in warns:
        print("warn: " + w)
    refused = any(w.startswith(REFUSED) for w in warns)
    todo = [s for s in steps if s["ops"]]
    if not todo:
        print("nothing to change: everything is already set." if not refused else
              "nothing could be changed; see the refusal above.")
        return 1 if refused else 0
    print("changes %s:" % ("that would be made" if a.dry_run else "to be made"))
    for s in todo:
        print("* " + s["title"])
        for op in s["ops"]:
            print("    " + _describe(op))
    if a.dry_run:
        print("dry run: nothing was changed.")
        if not _is_admin():
            _print_dry_run_elevated(a)
        return 1 if refused else 0
    if not a.yes:
        try:
            ans = input("Apply these changes? Old values are saved to %s [y/N] " % _undo_where())
        except EOFError:
            ans = ""
        if ans.strip().lower() not in ("y", "yes"):
            print("cancelled, nothing changed.")
            return 1
    try:
        save_undo(steps)
    except (OSError, ValueError, SetupError) as e:
        print("error: cannot save the undo record, so nothing was changed: %s" % e)
        return 1
    failed = 0
    fw_failed = False
    for s in todo:
        if s["id"] == "rdp" and fw_failed:
            failed += 1
            print("SKIP  %s: a firewall step failed, Remote Desktop is not turned on without it" % s["title"])
            continue
        if s["id"] == "rdp":
            why = _firewall_still_open()
            if why:
                failed += 1
                print("SKIP  %s: %s" % (s["title"], why))
                continue
        for op in s["ops"]:
            err = _exec(op)
            if err:
                failed += 1
                fw_failed = fw_failed or s["id"].startswith("fw_")
                print("FAIL  %s: %s" % (s["title"], err))
                break
        else:
            print("done  " + s["title"])
    if failed:
        print("%d step(s) failed or skipped; `undo` restores what was recorded." % failed)
        return 1
    if refused:
        print("setup is incomplete (see the refusal above). Undo with: python -m vobank_wake undo")
        return 1
    print("all done. Undo with: python -m vobank_wake undo")
    return 0


# --------------------------------------------------------------------------- undo

def validate_undo(doc: Any, adapters: Optional[List[Dict[str, str]]]) -> List[str]:
    """Check an undo record against an allowlist; returns all problems (empty = safe to use as a whole)."""
    top, per = validate_undo_steps(doc, adapters)
    return top + [e for errs in per.values() for e in errs]


def validate_undo_steps(doc: Any, adapters: Optional[List[Dict[str, str]]]) -> Tuple[List[str], Dict[str, List[str]]]:
    """Check an undo record against an allowlist, step by step.

    Returns (problems with the record as a whole, {step id: problems of that step}); a step that is not in the
    second dict is safe to use. ``adapters`` (the current physical adapters) lets adapter names and devices be
    matched against reality; None checks the structure only. Nothing read from the record is ever used without
    passing this."""
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("steps"), dict):
        return ["not a version 1 undo record"], {}
    per: Dict[str, List[str]] = {}
    names = {a.get("Name") for a in adapters} if adapters is not None else None
    descs = {a.get("Description") for a in adapters} if adapters is not None else None

    def reg_ok(v: Any) -> bool:
        return v is None or v == UNKNOWN or (type(v) is int and v in (0, 1))

    for sid, st in doc["steps"].items():
        errs: List[str] = []
        if not isinstance(st, dict):
            errs.append("step %r is not an object" % sid)
        elif sid == "wake_magic":
            ad = st.get("adapters")
            if not isinstance(ad, dict) or len(ad) > 32:
                errs.append("wake_magic: bad adapter list")
            else:
                for an, v in ad.items():
                    if not _clean_name(an):
                        errs.append("wake_magic: bad adapter name")
                    elif v not in ("Enabled", "Disabled", "Unsupported", UNKNOWN):
                        errs.append("wake_magic: unexpected value %r" % (v,))
                    elif v in ("Enabled", "Disabled") and names is not None and an not in names:
                        errs.append("wake_magic: network adapter %r does not exist on this PC (undo skips this step "
                                    "and leaves the card as it is; its old value stays in the record)" % an)
        elif sid == "wake_device":
            dv = st.get("devices")
            if not isinstance(dv, dict) or len(dv) > 32:
                errs.append("wake_device: bad device list")
            else:
                for dn, armed in dv.items():
                    if not _clean_name(dn):
                        errs.append("wake_device: bad device name")
                    elif not (type(armed) is bool or armed == UNKNOWN):
                        errs.append("wake_device: 'armed' must be true or false")
                    elif armed is False and descs is not None and dn not in descs:
                        errs.append("wake_device: device %r is not a network adapter of this PC" % dn)
        elif sid == "fast_startup":
            if not reg_ok(st.get("HiberbootEnabled")) or "HiberbootEnabled" not in st:
                errs.append("fast_startup: HiberbootEnabled must be 0 or 1")
        elif sid == "rdp":
            for k in ("fDenyTSConnections", "UserAuthentication"):
                if k not in st or not reg_ok(st[k]):
                    errs.append("rdp: %s must be 0 or 1" % k)
        elif sid == "fw_rule":
            if st.get("name") != RULE_NAME:
                errs.append("fw_rule: unexpected rule name")
        elif sid == "fw_stock":
            rl = st.get("rules")
            if not isinstance(rl, dict) or len(rl) > 50:
                errs.append("fw_stock: bad rule list")
            else:
                for rn, r in rl.items():
                    if not (RULE_NAME_RE.fullmatch(rn) and isinstance(r, dict) and _valid_profile(r.get("profile"))
                            and type(r.get("enabled")) is bool):
                        errs.append("fw_stock: bad rule entry %r" % (rn,))
        elif sid == "run_entry":
            v, w = st.get("value"), st.get("wrote")
            if not (v is None or v == UNKNOWN or (isinstance(v, str) and RUN_VALUE_RE.fullmatch(v))):
                errs.append("run_entry: the old logon entry is not of the form \"program.exe\" [\"argument\" ...]")
            elif not (w is None or (isinstance(w, str) and RUN_VALUE_RE.fullmatch(w))) or set(st) - {"value", "wrote"}:
                errs.append("run_entry: the logon entry written is not of the form \"program.exe\" [\"argument\" ...]")
        else:
            errs.append("unknown step %r" % sid)
        if errs:
            per[sid] = errs
    return [], per


def build_undo_ops(doc: Dict[str, Any], skipped: Optional[Set[str]] = None) \
        -> Tuple[List[Tuple[str, Dict[str, Any]]], List[str]]:
    """Inverse operations (title, op) and warnings for a VALIDATED undo record.

    A value recorded as unknown or unsupported is skipped with a warning (nothing was changed for it)."""
    st = doc.get("steps", {})
    ops: List[Tuple[str, Dict[str, Any]]] = []
    warns: List[str] = []
    for an, v in (st.get("wake_magic") or {}).get("adapters", {}).items():
        if v in ("Enabled", "Disabled"):
            ops.append(("restore wake on magic packet of %s (%s)" % (an, v), _cmd_op(_ps(
                "Set-NetAdapterPowerManagement -Name %s -WakeOnMagicPacket %s" % (_q(an), v)))))
        else:
            warns.append("skipped wake on magic packet of %s: recorded value is %s (setup did not change it)"
                         % (an, v))
    for dn, armed in (st.get("wake_device") or {}).get("devices", {}).items():
        if armed is False:
            ops.append(("stop %s waking the computer" % dn, _cmd_op([winpaths.system_exe("powercfg.exe"), "/devicedisablewake", dn])))
        elif armed == UNKNOWN:
            warns.append("skipped the wake-armed device %s: its state was unknown (setup did not change it)" % dn)
    if "fast_startup" in st:
        v = st["fast_startup"]["HiberbootEnabled"]
        if v == UNKNOWN:
            warns.append("skipped fast startup: its value was unknown (setup did not change it)")
        else:
            ops.append(("restore fast startup", _reg_op("HKLM", POWER_KEY, "HiberbootEnabled", v)))
    if "rdp" in st:
        r = st["rdp"]
        for title, key, path in (("restore Remote Desktop switch", "fDenyTSConnections", TS_KEY),
                                 ("restore NLA", "UserAuthentication", RDP_TCP_KEY)):
            if r[key] == UNKNOWN:
                warns.append("skipped %s: its value was unknown (setup did not change it)" % key)
            else:
                ops.append((title, _reg_op("HKLM", path, key, r[key])))
    ops.append(("remove our firewall rule", _cmd_op(_ps(
        "$r = Get-NetFirewallRule -Name %s -ErrorAction SilentlyContinue; if ($r) { $r | Remove-NetFirewallRule -ErrorAction Stop }; exit 0" % _q(RULE_NAME)))))
    for rn, r in st.get("fw_stock", {}).get("rules", {}).items():
        ops.append(("restore firewall rule %s" % rn, _cmd_op(_ps(
            "Set-NetFirewallRule -Name %s -Profile %s -Enabled %s"
            % (_q(rn), r["profile"], "True" if r["enabled"] else "False")))))
    if "run_entry" in (skipped or ()):
        pass   # an invalid record of the old logon entry: leave the entry as it is
    elif "run_entry" in st:
        rops, rwarns = _run_entry_undo(st["run_entry"].get("value"), st["run_entry"].get("wrote"))
        ops += rops
        warns += rwarns
    # no run_entry step: this record never wrote the sign-in entry, so it is not touched (another record may own it)
    return ops, warns


def cmd_undo(argv: List[str]) -> int:
    """``undo [--dry-run]``: restore what the HKLM undo record holds, step by step. A step that fails validation
    (for example a renamed adapter) is skipped with a warning and the rest is restored; exit code 1 then."""
    ap = argparse.ArgumentParser(prog="vobank_wake undo")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--logon-only", action="store_true")
    a = ap.parse_args(argv)
    if not _is_windows():
        print("undo is Windows-only.")
        return 2
    if a.logon_only:
        return undo_logon_only(a.dry_run)
    if not a.dry_run and not _is_admin():
        _print_elevated(["undo"], "undo")
        return 2
    hive = "HKLM"
    where = _undo_where(hive)
    try:
        raw = read_undo_record(hive)
    except OSError as e:
        print("cannot read %s: %s" % (where, e))
        return 1
    if raw is None:
        print("nothing to undo: there is no record at %s." % where)
        return 0
    try:
        doc = json.loads(raw)
    except ValueError as e:
        print("cannot read the record at %s: %s" % (where, e))
        return 1
    adapters, awhy = read_adapters()
    top, per = validate_undo_steps(doc, adapters or None)
    if not top and not adapters:   # adapter names cannot be checked: steps that need them are skipped
        for sid, st in doc["steps"].items():
            if not isinstance(st, dict):
                continue
            ad, dv = st.get("adapters"), st.get("devices")
            if (sid == "wake_magic" and isinstance(ad, dict) and any(v in ("Enabled", "Disabled") for v in ad.values())) \
                    or (sid == "wake_device" and isinstance(dv, dict) and any(v is False for v in dv.values())):
                per.setdefault(sid, []).append("cannot check the network adapter names (%s)"
                                               % (awhy or "no adapters"))
    if top or (doc["steps"] and len(per) == len(doc["steps"])):
        print("refusing to undo: the record at %s is not one this tool wrote (nothing was changed):" % where)
        for e in top + [e for errs in per.values() for e in errs]:
            print("  - " + e)
        return 1
    skipped = sorted(per)
    for sid in skipped:
        print("warn: skipped step %s, left as it is: %s" % (sid, "; ".join(per[sid])))
    good = {"version": 1, "steps": {k: v for k, v in doc["steps"].items() if k not in per}}
    ops, uwarns = build_undo_ops(good, set(skipped))
    for w in uwarns:
        print("warn: " + w)
    failed = 0
    for title, op in ops:
        print("* " + title)
        print("    " + _describe(op))
        if a.dry_run:
            continue
        err = _exec(op)
        if err:
            failed += 1
            print("  FAIL: " + err)
    if a.dry_run:
        print("dry run: nothing was changed.%s" % (" %d step(s) would be skipped." % len(skipped) if skipped else ""))
        return 1 if skipped else 0
    if failed:
        print("%d step(s) failed; the record is kept so you can retry." % failed)
        return 1
    done = "undo-done-" + time.strftime("%Y%m%d-%H%M%S")
    try:
        REG.set(hive, UNDO_KEY, done, raw)
        REG.delete(hive, UNDO_KEY, UNDO_VALUE)
    except OSError as e:
        print("restored, but the record could not be moved aside: %s" % e)
        return 1
    print("undone; record kept as %s value %s" % (where.rsplit(" value ", 1)[0], done))
    if skipped:
        print("%d step(s) were skipped (see above); their old values stay in that record." % len(skipped))
        return 1
    return 0


# --------------------------------------------------------------------------- entry

def main(argv: List[str]) -> int:
    """Entry point for ``python -m vobank_wake {doctor,setup,undo}``."""
    if not argv or argv[0] not in ("doctor", "setup", "undo"):
        print("usage: pcsetup {doctor [--json] | setup [--project PATH] [--editor vs|code] [--dry-run] [--yes] "
              "[--logon-only] | undo [--dry-run] [--logon-only]}")
        return 2
    return {"doctor": cmd_doctor, "setup": cmd_setup, "undo": cmd_undo}[argv[0]](list(argv[1:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
