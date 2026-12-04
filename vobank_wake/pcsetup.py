"""Windows PC side of vobank-wake: ``doctor`` (read-only), ``setup`` and ``undo``.

Every system command goes through :func:`_run`; registry access goes through the
object :data:`REG`; the admin test is :func:`_is_admin`.  Tests replace these three
(plus :func:`_is_windows`) with fakes, so nothing here needs to touch a real PC
under test.  Standard library only.

CLI (called by ``python -m vobank_wake``)::

    doctor [--json]
    setup [--project PATH] [--editor vs|code] [--dry-run] [--yes]
    undo [--dry-run]

Exit codes: doctor 0 (1 if some check is FAIL), setup/undo 0 ok, 1 error/declined,
2 not elevated or not Windows.  It never touches passwords, accounts, BitLocker,
and never disables the firewall.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

RULE_NAME = "vobank-wake-rdp-tailscale"
RULE_DISPLAY = "vobank-wake RDP via Tailscale"
TAILSCALE_RANGE = "100.64.0.0/10"
RUN_VALUE = "vobank-wake-open"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
POWER_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Power"
TS_KEY = r"SYSTEM\CurrentControlSet\Control\Terminal Server"
RDP_TCP_KEY = TS_KEY + r"\WinStations\RDP-Tcp"
NT_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"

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

    A missing program gives rc 127; a timeout gives rc 124.
    """
    try:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=60)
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


def _q(s: str) -> str:
    """Quote for a PowerShell single-quoted string."""
    return "'" + s.replace("'", "''") + "'"


def _ps(script: str) -> List[str]:
    """argv for a PowerShell command (changes)."""
    return ["powershell", "-NoProfile", "-Command", script]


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


def _undo_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "vobank-wake")


def _undo_path() -> str:
    return os.path.join(_undo_dir(), "undo.json")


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
    rc, out, err = _run(["powercfg", "/devicequery", "wake_armed"])
    if rc != 0:
        return None, (_oneline(err) or _oneline(out) or "powercfg failed (rc=%s)" % rc)
    names = [ln.strip() for ln in out.splitlines() if ln.strip() and ln.strip().upper() != "NONE"]
    return names, None


def read_firewall() -> Tuple[Optional[List[Dict[str, str]]], Optional[str]]:
    """Enabled inbound allow rules that cover TCP 3389 (name, display, profile, remote)."""
    rc, out, err = _run(_psq(
        "Get-NetFirewallPortFilter -Protocol TCP | Where-Object { $_.LocalPort -contains '3389' } | "
        "ForEach-Object { $r = $_ | Get-NetFirewallRule; "
        "if ($r.Enabled -eq 'True' -and $r.Direction -eq 'Inbound' -and $r.Action -eq 'Allow') { "
        "$a = $r | Get-NetFirewallAddressFilter; [pscustomobject]@{Name=[string]$r.Name;"
        "Display=[string]$r.DisplayName;Profile=[string]$r.Profile;"
        "Remote=(@($a.RemoteAddress) -join ',')} } } | ConvertTo-Json -Compress"))
    if rc != 0:
        return None, (_oneline(err) or "firewall query failed (rc=%s)" % rc)
    return _as_list(_json(out)), None


def read_tailscale() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(ip, dns name, problem). ip is None when Tailscale is missing or down."""
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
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
    """Location of vswhere.exe."""
    pf = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    return os.path.join(pf, "Microsoft Visual Studio", "Installer", "vswhere.exe")


def find_devenv() -> Optional[str]:
    """Path of the latest devenv.exe via vswhere."""
    rc, out, _ = _run([vswhere_path(), "-latest", "-property", "productPath"])
    line = out.strip().splitlines()[0].strip() if out.strip() else ""
    return line if rc == 0 and line else None


def find_code() -> str:
    """Path of VS Code (Code.exe if found, else the bare name ``code``)."""
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles")):
        if base:
            p = os.path.join(base, "Programs", "Microsoft VS Code", "Code.exe") \
                if base == os.environ.get("LOCALAPPDATA") else os.path.join(base, "Microsoft VS Code", "Code.exe")
            if os.path.exists(p):
                return p
    return shutil.which("code") or "code"


def is_tailscale_only(remote: str) -> bool:
    """True when a rule's remote address list is only the Tailscale range."""
    parts = [p.strip() for p in remote.split(",") if p.strip()]
    return bool(parts) and all(p == TAILSCALE_RANGE for p in parts)


def _has_public(profile: str) -> bool:
    p = profile.lower()
    return "public" in p or "any" in p or "all" in p


# --------------------------------------------------------------------------- doctor

def _chk(cid: str, status: str, what: str, fix: Optional[str] = None) -> Dict[str, Any]:
    return {"id": cid, "status": status, "what": what, "fix": fix}


def run_doctor() -> Dict[str, Any]:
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

    rules, fwhy = read_firewall()
    if rules is None:
        checks.append(_chk("firewall", "warn", "could not read firewall rules: " + (fwhy or ""),
                           "run doctor from an elevated prompt"))
    else:
        ours = [r for r in rules if r.get("Name") == RULE_NAME]
        others = [r for r in rules if r.get("Name") != RULE_NAME]
        bad = [r for r in others if not is_tailscale_only(r.get("Remote", "")) and _has_public(r.get("Profile", ""))]
        lan = [r for r in others if not is_tailscale_only(r.get("Remote", "")) and r not in bad]
        if bad:
            checks.append(_chk("firewall", "FAIL", "rule(s) let RDP (3389) in on the Public profile from anywhere: "
                               + ", ".join(r.get("Display") or r.get("Name", "?") for r in bad),
                               "setup disables the Public profile of stock Remote Desktop rules (%s)" % elev))
        elif not ours:
            checks.append(_chk("firewall", "warn", 'rule "%s" not present' % RULE_DISPLAY,
                               "setup adds it (%s)" % elev))
        elif lan:
            checks.append(_chk("firewall", "warn", "RDP also allowed on the home LAN by: "
                               + ", ".join(r.get("Display") or r.get("Name", "?") for r in lan),
                               "fine at home; remove if you want Tailscale only"))
        else:
            checks.append(_chk("firewall", "ok", "RDP only reachable from the Tailscale range"))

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
    a = ap.parse_args(argv)
    if not _is_windows():
        msg = "The PC side of vobank-wake is Windows-only; run doctor on the Windows PC."
        if a.json:
            print(json.dumps({"windows": False, "message": msg}))
        else:
            print(msg)
        return 0
    rep = run_doctor()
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


def _safe_get(hive: str, path: str, name: str) -> Any:
    try:
        return REG.get(hive, path, name)
    except Exception:
        return None


def build_plan(project: Optional[str], editor: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Read the current state and build the steps still needed.

    Each step: ``{id, title, old, ops, undo_ops}``; steps already in the wanted state
    are left out, so the plan is idempotent.  Returns (steps, warnings).
    """
    steps: List[Dict[str, Any]] = []
    warns: List[str] = []

    adapters, why = read_adapters()
    nic, wifi = pick_nic(adapters)
    if nic is None:
        warns.append("no network adapter found (%s); skipping the wake steps" % (why or "none physical"))
    else:
        if wifi:
            warns.append("no wired adapter found; using Wi-Fi adapter %s (wake over Wi-Fi rarely works)" % nic["Name"])
        name, desc = nic["Name"], nic.get("Description", "")
        pm, _ = read_power(name)
        old = (pm or {}).get("WakeOnMagicPacket", "")
        if old.lower() != "enabled":
            steps.append({
                "id": "wake_magic", "title": "wake on magic packet on adapter %s" % name,
                "old": {"adapter": name, "value": old or "Disabled"},
                "ops": [_cmd_op(_ps("Set-NetAdapterPowerManagement -Name %s -WakeOnMagicPacket Enabled" % _q(name)))]})
        armed, _ = read_wake_armed()
        if armed is None or not any(desc.lower() == a.lower() for a in armed):
            steps.append({
                "id": "wake_device", "title": "allow %s to wake the computer" % desc,
                "old": {"device": desc, "armed": False},
                "ops": [_cmd_op(["powercfg", "/deviceenablewake", desc])]})

    hb = _safe_get("HKLM", POWER_KEY, "HiberbootEnabled")
    if hb != 0:
        steps.append({"id": "fast_startup", "title": "turn fast startup off",
                      "old": {"HiberbootEnabled": hb},
                      "ops": [_reg_op("HKLM", POWER_KEY, "HiberbootEnabled", 0)]})

    deny = _safe_get("HKLM", TS_KEY, "fDenyTSConnections")
    nla = _safe_get("HKLM", RDP_TCP_KEY, "UserAuthentication")
    ops = []
    if deny != 0:
        ops.append(_reg_op("HKLM", TS_KEY, "fDenyTSConnections", 0))
    if nla != 1:
        ops.append(_reg_op("HKLM", RDP_TCP_KEY, "UserAuthentication", 1))
    if ops:
        steps.append({"id": "rdp", "title": "turn Remote Desktop on with NLA",
                      "old": {"fDenyTSConnections": deny, "UserAuthentication": nla}, "ops": ops})

    rules, _ = read_firewall()
    rules = rules or []
    if not any(r.get("Name") == RULE_NAME and is_tailscale_only(r.get("Remote", "")) for r in rules):
        steps.append({
            "id": "fw_rule", "title": 'firewall rule "%s": TCP 3389 from %s only' % (RULE_DISPLAY, TAILSCALE_RANGE),
            "old": {"name": RULE_NAME},
            "ops": [_cmd_op(_ps("Remove-NetFirewallRule -Name %s -ErrorAction SilentlyContinue" % _q(RULE_NAME))),
                    _cmd_op(_ps("New-NetFirewallRule -Name %s -DisplayName %s -Direction Inbound -Action Allow "
                                "-Protocol TCP -LocalPort 3389 -RemoteAddress %s -Profile Any"
                                % (_q(RULE_NAME), _q(RULE_DISPLAY), TAILSCALE_RANGE)))]})
    stock = [r for r in rules if r.get("Name", "").startswith("RemoteDesktop-") and _has_public(r.get("Profile", ""))]
    if stock:
        entries, ops = [], []
        for r in stock:
            prof = r["Profile"].replace(" ", "")
            keep = [p for p in ("Domain", "Private") if prof.lower() in ("any", "all") or p.lower() in prof.lower()]
            entries.append({"name": r["Name"], "profile": prof, "enabled": True})
            if keep:
                ops.append(_cmd_op(_ps("Set-NetFirewallRule -Name %s -Profile %s" % (_q(r["Name"]), ",".join(keep)))))
            else:
                ops.append(_cmd_op(_ps("Set-NetFirewallRule -Name %s -Enabled False" % _q(r["Name"]))))
        steps.append({"id": "fw_stock", "title": "stock Remote Desktop firewall rules: not on the Public profile",
                      "old": {"rules": entries}, "ops": ops})

    if project:
        target = solution_target(project)
        cmdline = None
        if editor == "code":
            cmdline = '"%s" "%s"' % (find_code(), project)
        else:
            devenv = find_devenv()
            if devenv:
                cmdline = '"%s" "%s"' % (devenv, target)
            else:
                warns.append("Visual Studio not found by vswhere; logon entry skipped (try --editor code)")
        if cmdline is not None:
            cur = _safe_get("HKCU", RUN_KEY, RUN_VALUE)
            if cur != cmdline:
                steps.append({"id": "run_entry", "title": "logon entry %s -> %s" % (RUN_VALUE, cmdline),
                              "old": {"value": cur}, "ops": [_reg_op("HKCU", RUN_KEY, RUN_VALUE, cmdline)]})
    else:
        warns.append("no --project given; the logon entry is not set")
    return steps, warns


def _atomic_write(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save_undo(steps: List[Dict[str, Any]]) -> None:
    """Merge the old values of ``steps`` into undo.json (first recorded value wins), atomically."""
    path = _undo_path()
    doc: Dict[str, Any] = {"version": 1, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": {}}
    try:
        with open(path, encoding="utf-8") as f:
            prev = json.load(f)
        if isinstance(prev, dict) and isinstance(prev.get("steps"), dict):
            doc = prev
    except (OSError, ValueError):
        pass
    for s in steps:
        doc["steps"].setdefault(s["id"], s["old"])
    _atomic_write(path, doc)


def _elevated_command(argv: List[str]) -> str:
    args = " ".join(["-m", "vobank_wake", "setup"] + [a for a in argv if a != "--dry-run"])
    return "powershell -Command \"Start-Process -Verb RunAs -FilePath '%s' -ArgumentList '%s'\"" % (sys.executable, args)


def cmd_setup(argv: List[str]) -> int:
    """``setup``: see module docstring."""
    ap = argparse.ArgumentParser(prog="vobank_wake setup")
    ap.add_argument("--project")
    ap.add_argument("--editor", choices=["vs", "code"], default="vs")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    if not _is_windows():
        print("setup is Windows-only.")
        return 2
    if not a.dry_run and not _is_admin():
        print("setup needs an elevated (administrator) prompt. Run:\n  " + _elevated_command(argv))
        return 2
    steps, warns = build_plan(a.project, a.editor)
    for w in warns:
        print("warn: " + w)
    if not steps:
        print("nothing to change: everything is already set.")
        return 0
    print("changes %s:" % ("that would be made" if a.dry_run else "to be made"))
    for s in steps:
        print("* " + s["title"])
        for op in s["ops"]:
            print("    " + _describe(op))
    if a.dry_run:
        print("dry run: nothing was changed.")
        return 0
    if not a.yes:
        try:
            ans = input("Apply these changes? Old values are saved to %s [y/N] " % _undo_path())
        except EOFError:
            ans = ""
        if ans.strip().lower() not in ("y", "yes"):
            print("cancelled, nothing changed.")
            return 1
    save_undo(steps)
    failed = 0
    for s in steps:
        for op in s["ops"]:
            err = _exec(op)
            if err:
                failed += 1
                print("FAIL  %s: %s" % (s["title"], err))
                break
        else:
            print("done  " + s["title"])
    if failed:
        print("%d step(s) failed; `undo` restores what was recorded." % failed)
        return 1
    print("all done. Undo with: python -m vobank_wake undo")
    return 0


# --------------------------------------------------------------------------- undo

def build_undo_ops(doc: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    """Inverse operations (title, op) for an undo.json document."""
    st = doc.get("steps", {})
    ops: List[Tuple[str, Dict[str, Any]]] = []
    w = st.get("wake_magic")
    if w:
        ops.append(("restore wake on magic packet (%s)" % w["value"], _cmd_op(_ps(
            "Set-NetAdapterPowerManagement -Name %s -WakeOnMagicPacket %s" % (_q(w["adapter"]), w["value"])))))
    d = st.get("wake_device")
    if d and not d.get("armed"):
        ops.append(("stop %s waking the computer" % d["device"], _cmd_op(["powercfg", "/devicedisablewake", d["device"]])))
    if "fast_startup" in st:
        ops.append(("restore fast startup", _reg_op("HKLM", POWER_KEY, "HiberbootEnabled",
                                                    st["fast_startup"]["HiberbootEnabled"])))
    if "rdp" in st:
        r = st["rdp"]
        ops.append(("restore Remote Desktop switch", _reg_op("HKLM", TS_KEY, "fDenyTSConnections", r["fDenyTSConnections"])))
        ops.append(("restore NLA", _reg_op("HKLM", RDP_TCP_KEY, "UserAuthentication", r["UserAuthentication"])))
    ops.append(("remove our firewall rule", _cmd_op(_ps(
        "Remove-NetFirewallRule -Name %s -ErrorAction SilentlyContinue" % _q(RULE_NAME)))))
    for r in st.get("fw_stock", {}).get("rules", []):
        ops.append(("restore firewall rule %s" % r["name"], _cmd_op(_ps(
            "Set-NetFirewallRule -Name %s -Profile %s -Enabled True" % (_q(r["name"]), r["profile"])))))
    old_run = st.get("run_entry", {}).get("value") if "run_entry" in st else None
    ops.append(("remove/restore logon entry", _reg_op("HKCU", RUN_KEY, RUN_VALUE, old_run)))
    return ops


def cmd_undo(argv: List[str]) -> int:
    """``undo [--dry-run]``."""
    ap = argparse.ArgumentParser(prog="vobank_wake undo")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not _is_windows():
        print("undo is Windows-only.")
        return 2
    if not a.dry_run and not _is_admin():
        print("undo needs an elevated (administrator) prompt. Run:\n  "
              + _elevated_command(argv).replace(" setup", " undo"))
        return 2
    path = _undo_path()
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        print("nothing to undo: %s does not exist." % path)
        return 0
    except (OSError, ValueError) as e:
        print("cannot read %s: %s" % (path, e))
        return 1
    ops = build_undo_ops(doc)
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
        print("dry run: nothing was changed.")
        return 0
    if failed:
        print("%d step(s) failed; undo.json kept so you can retry." % failed)
        return 1
    done = path + ".done-" + time.strftime("%Y%m%d-%H%M%S")
    os.replace(path, done)
    print("undone; record moved to " + done)
    return 0


# --------------------------------------------------------------------------- entry

def main(argv: List[str]) -> int:
    """Entry point for ``python -m vobank_wake {doctor,setup,undo}``."""
    if not argv or argv[0] not in ("doctor", "setup", "undo"):
        print("usage: pcsetup {doctor [--json] | setup [--project PATH] [--editor vs|code] [--dry-run] [--yes] "
              "| undo [--dry-run]}")
        return 2
    return {"doctor": cmd_doctor, "setup": cmd_setup, "undo": cmd_undo}[argv[0]](list(argv[1:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
