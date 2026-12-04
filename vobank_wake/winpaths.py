"""Trusted Windows locations for programs started by code that may run ELEVATED.

The environment (PATH, ``ProgramFiles(x86)``, ``windir`` ...) is user-writable through HKCU\\Environment, so an
elevated process must never resolve a program through it.  The folders here come from Windows itself:
``GetSystemDirectoryW`` and ``SHGetKnownFolderPath``.  Nothing searches PATH.  Standard library only.

Tests replace :func:`_system_directory` and :func:`_known_folder` (the only two functions that call Windows).
"""
from __future__ import annotations

import os
from typing import Dict, Optional

FOLDERID_PROGRAM_FILES = "{905e63b6-c1bf-494e-b29c-65b732d3d21a}"
FOLDERID_PROGRAM_FILES_X86 = "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}"
_DEFAULT_SYSTEM = r"C:\Windows\System32"        # fixed literals, used only if the Windows call fails
_DEFAULT_PF = r"C:\Program Files"
_DEFAULT_PF86 = r"C:\Program Files (x86)"


def _system_directory() -> Optional[str]:
    """``GetSystemDirectoryW`` (the real System32), or None."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(520)
        n = ctypes.windll.kernel32.GetSystemDirectoryW(buf, 520)  # type: ignore[attr-defined]
        return buf.value if 0 < n < 520 else None
    except Exception:
        return None


def _known_folder(folder_id: str) -> Optional[str]:
    """``SHGetKnownFolderPath`` for a FOLDERID GUID string, or None."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        import uuid
        u = uuid.UUID(folder_id)
        g = GUID(u.time_low, u.time_mid, u.time_hi_version,
                 (ctypes.c_ubyte * 8)(*(bytes([u.clock_seq_hi_variant, u.clock_seq_low]) + u.node.to_bytes(6, "big"))))
        shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32  # type: ignore[attr-defined]
        shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                                                 ctypes.POINTER(ctypes.c_void_p)]
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ptr = ctypes.c_void_p()
        if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(ptr)) != 0:
            return None
        try:
            return ctypes.wstring_at(ptr.value)
        finally:
            ole32.CoTaskMemFree(ptr)
    except Exception:
        return None


def system32() -> str:
    return _system_directory() or _DEFAULT_SYSTEM


def program_files() -> str:
    return _known_folder(FOLDERID_PROGRAM_FILES) or _DEFAULT_PF


def program_files_x86() -> str:
    return _known_folder(FOLDERID_PROGRAM_FILES_X86) or _DEFAULT_PF86


def system_exe(name: str) -> str:
    """Absolute path of a System32 program, e.g. ``system_exe("powercfg.exe")``."""
    return os.path.join(system32(), name)


def powershell_exe() -> str:
    return os.path.join(system32(), "WindowsPowerShell", "v1.0", "powershell.exe")


def tailscale_exe() -> str:
    """Tailscale's standard install path only (no PATH search)."""
    return os.path.join(program_files(), "Tailscale", "tailscale.exe")


def vswhere_exe() -> str:
    return os.path.join(program_files_x86(), "Microsoft Visual Studio", "Installer", "vswhere.exe")


def is_under(path: str, folder: str) -> bool:
    """True when ``path`` is an absolute path inside ``folder`` (case-insensitive, ``..`` resolved)."""
    if not path or not os.path.isabs(path):
        return False
    p = os.path.normcase(os.path.normpath(path))
    f = os.path.normcase(os.path.normpath(folder)).rstrip("\\/") + os.sep
    return p.startswith(f)


def in_program_files(path: str) -> bool:
    return is_under(path, program_files()) or is_under(path, program_files_x86())


def vscode_candidates(local_appdata: Optional[str] = None) -> list:
    """Standard VS Code ``code.cmd`` locations: Program Files, then the per-user install (the latter runs at the
    user's own sign-in, not elevated).  ``local_appdata`` is the user's folder (from the profile, not elevated use)."""
    out = [os.path.join(program_files(), "Microsoft VS Code", "bin", "code.cmd")]
    if local_appdata:
        out.append(os.path.join(local_appdata, "Programs", "Microsoft VS Code", "bin", "code.cmd"))
    return out


# Variables a child may inherit as they are: names and identities, never anything that decides which code loads.
_KEEP = ("USERNAME", "USERDOMAIN", "USERPROFILE", "COMPUTERNAME", "SystemDrive", "PROCESSOR_ARCHITECTURE",
         "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS", "OS", "LOCALAPPDATA", "APPDATA", "ProgramData",
         "PUBLIC", "ALLUSERSPROFILE", "HOMEDRIVE", "HOMEPATH")


def clean_env() -> Dict[str, str]:
    """Environment for child processes, built from an allowlist: an elevated process inherits the user's own
    variables (HKCU\\Environment, which the user can write), so nothing that decides which code is loaded is passed
    on (COR_*/DOTNET_* profilers, PSModulePath, PATH, PATHEXT, ComSpec, __PSLockdownPolicy, ...). Paths come from
    Windows' known folders; PowerShell's module path is pinned to the system modules (Program Files is added by
    PowerShell itself), so modules in the user's Documents are never loaded."""
    env = {k: os.environ[k] for k in _KEEP if k in os.environ}
    sysdir = system32()
    win = os.path.dirname(sysdir)
    env["SystemRoot"] = env["windir"] = win
    env["ComSpec"] = os.path.join(sysdir, "cmd.exe")
    env["ProgramFiles"] = program_files()
    env["ProgramFiles(x86)"] = program_files_x86()
    env["PATH"] = os.pathsep.join([sysdir, win, os.path.join(sysdir, "Wbem"),
                                   os.path.join(sysdir, "WindowsPowerShell", "v1.0")])
    env["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"
    env["PSModulePath"] = os.path.join(sysdir, "WindowsPowerShell", "v1.0", "Modules")
    env["TEMP"] = env["TMP"] = os.path.join(win, "Temp") if _is_admin() else os.environ.get("TEMP", os.path.join(win, "Temp"))
    return env


def _is_admin() -> bool:
    """True in an elevated process (then the child's TEMP is the Windows temp folder, not the user's)."""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:   # not Windows, or no shell32
        return False
