"""Tests for vobank_wake.pcsetup with a fake runner and fake registry (never touches the real PC)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from vobank_wake import pcsetup as P
from vobank_wake import winpaths

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
DESC = "Intel(R) Ethernet Controller (3) I225-V #2"
SYS32 = r"C:\Windows\System32"
PF = r"C:\Program Files"
PF86 = r"C:\Program Files (x86)"
DEVENV = PF + r"\Microsoft Visual Studio\2022\Community\Common7\IDE\devenv.exe"
POWERCFG = SYS32 + r"\powercfg.exe"
POWERSHELL = SYS32 + r"\WindowsPowerShell\v1.0\powershell.exe"
TAILSCALE = PF + r"\Tailscale\tailscale.exe"
VSWHERE = PF86 + r"\Microsoft Visual Studio\Installer\vswhere.exe"


def fake_known_folder(folder_id):
    return {winpaths.FOLDERID_PROGRAM_FILES: PF, winpaths.FOLDERID_PROGRAM_FILES_X86: PF86}[folder_id]
OLD_RUN = '"C:\\old\\app.exe" "C:\\old\\proj"'


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def stock_rules(profile):
    """The two stock Remote Desktop rules (TCP and UDP) with the given profile list."""
    return [dict(r, Profile=profile) for r in json.loads(fixture("firewall.json"))]


class FakeReg:
    """Dict-backed registry."""

    def __init__(self, data=None):
        self.data = dict(data or {})
        self.writes = []

    def get(self, hive, path, name):
        return self.data.get((hive, path, name))

    def set(self, hive, path, name, value):
        self.writes.append(("set", hive, path, name, value))
        self.data[(hive, path, name)] = value

    def delete(self, hive, path, name):
        self.writes.append(("delete", hive, path, name))
        self.data.pop((hive, path, name), None)


class FakeSystem:
    """Fake runner: answers queries from state, applies Set/New/Remove commands to state."""

    def __init__(self, adapters=None, armed=None, wol="Disabled", rules=None, tailscale=True, ts_adapter=True):
        self.adapters = adapters if adapters is not None else fixture("adapters.json")
        self.armed = fixture("wake_armed.txt").splitlines() if armed is None else armed
        self.wol = wol
        self.rules = stock_rules("Public") if rules is None else rules
        self.tailscale = tailscale
        self.ts_adapter = ts_adapter
        self.profiles = [{"Name": n, "Enabled": "True", "DefaultInboundAction": "NotConfigured"}
                         for n in ("Domain", "Private", "Public")]
        self.disabled = []   # stock rules turned off (the query lists enabled rules only)
        self.calls = []
        self.changes = []  # argv of every changing command

    def __call__(self, argv):
        self.calls.append(argv)
        if not os.path.isabs(argv[0]):
            raise AssertionError("argv[0] must be an absolute path: %r" % (argv,))
        exe = os.path.basename(argv[0]).lower()
        if exe == "icacls.exe":
            raise AssertionError("the undo record lives in the registry: no ACL commands: %r" % (argv,))
        if exe == "powercfg.exe":
            if argv[1] == "/devicequery":
                return 0, "\n".join(self.armed) + "\n", ""
            if argv[1] == "/deviceenablewake":
                self.changes.append(argv)
                self.armed.append(argv[2])
            elif argv[1] == "/devicedisablewake":
                self.changes.append(argv)
                self.armed = [a for a in self.armed if a != argv[2]]
            return 0, "", ""
        if exe == "vswhere.exe":
            return 0, DEVENV + "\n", ""
        if exe == "tailscale.exe":
            if not self.tailscale:
                return 127, "", "not found"
            if argv[1] == "ip":
                return 0, "100.101.102.103\n", ""
            return 0, json.dumps({"Self": {"DNSName": "mypc.tail1234.ts.net."}}), ""
        script = argv[-1]
        if "Get-NetAdapter -Name" in script and script.startswith("[Console]"):
            return 0, '"Tailscale"' if self.ts_adapter else "", ""
        if "Get-NetAdapter -Physical" in script:
            return 0, self.adapters, ""
        if "Get-NetIPAddress" in script:
            return 0, '"192.168.0.17"', ""
        if "Get-NetAdapterPowerManagement" in script and script.startswith("[Console]"):
            return 0, json.dumps({"WakeOnMagicPacket": self.wol, "WakeOnPattern": "Enabled",
                                  "AllowComputerToTurnOffDevice": "Enabled"}), ""
        if "Get-NetFirewallPortFilter" in script:
            return 0, json.dumps({"Rules": self.rules, "Profiles": self.profiles}), ""
        # changes
        self.changes.append(argv)
        if script.startswith("Set-NetAdapterPowerManagement"):
            self.wol = script.rsplit(" ", 1)[1]
        elif script.startswith("New-NetFirewallRule"):
            self.rules.append({"Name": P.RULE_NAME, "Display": P.RULE_DISPLAY, "Profile": "Any",
                               "Protocol": "TCP", "LocalPort": "3389", "Remote": P.TAILSCALE_RANGE,
                               "Program": "Any", "Service": "Any",
                               "Interface": "Tailscale" if "-InterfaceAlias 'Tailscale'" in script else "Any"})
        elif script.startswith("Remove-NetFirewallRule") or ("Remove-NetFirewallRule" in script
                                                             and script.startswith("$r = Get-NetFirewallRule")):
            self.rules = [r for r in self.rules if r["Name"] != P.RULE_NAME]
        elif script.startswith("Set-NetFirewallRule"):
            name = script.split("'")[1]
            for r in self.rules:
                if r["Name"] == name:
                    if "-Enabled False" in script and "-Profile" not in script:
                        self.disabled.append(r)
                        self.rules = [x for x in self.rules if x is not r]
                    elif "-Profile" in script:
                        r["Profile"] = script.split("-Profile ")[1].split(" ")[0]
            if "-Enabled True" in script:
                for r in [x for x in self.disabled if x["Name"] == name]:
                    self.disabled.remove(r)
                    self.rules.append(r)
        return 0, "", ""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sys = FakeSystem()
        p = mock.patch.object(P.checkin, "data_dir", return_value=os.path.join(self.tmp.name, "nodata"))
        p.start()
        self.addCleanup(p.stop)
        self.reg = FakeReg({
            ("HKLM", P.POWER_KEY, "HiberbootEnabled"): 1,
            ("HKLM", P.TS_KEY, "fDenyTSConnections"): 1,
            ("HKLM", P.RDP_TCP_KEY, "UserAuthentication"): 0,
        })
        self.admin = True
        for p in (mock.patch.object(P, "_run", lambda a: self.sys(a)),
                  mock.patch.object(winpaths, "_system_directory", lambda: SYS32),
                  mock.patch.object(winpaths, "_known_folder", fake_known_folder),
                  mock.patch.object(P, "REG", self.reg),
                  mock.patch.object(P, "_is_admin", lambda: self.admin),
                  mock.patch.object(P, "_is_windows", lambda: True)):
            p.start()
            self.addCleanup(p.stop)
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.proj)
        open(os.path.join(self.proj, "game.sln"), "w").close()

    def call(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = P.main(list(argv))
        return rc, out.getvalue()

    UNDO_REG = ("HKLM", P.UNDO_KEY, P.UNDO_VALUE)

    def read_undo_text(self):
        return self.reg.data[self.UNDO_REG]

    def read_undo(self):
        return json.loads(self.read_undo_text())

    def undo_exists(self):
        return self.UNDO_REG in self.reg.data

    def write_undo(self, doc):
        """Plant a record straight into the fake registry (not counted as a write by the code under test)."""
        self.reg.data[self.UNDO_REG] = json.dumps(doc)

    def system_data(self):
        """Registry content without the undo record values."""
        return {k: v for k, v in self.reg.data.items() if k[1] != P.UNDO_KEY}

    def sys_writes(self):
        """Registry writes other than to the undo record."""
        return [w for w in self.reg.writes if w[2] != P.UNDO_KEY]


class SetupTests(Base):
    def test_argv_per_step(self):
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        def ps(s):
            return [POWERSHELL, "-NoProfile", "-Command", s]
        ch = self.sys.changes
        self.assertIn(ps("Set-NetAdapterPowerManagement -Name 'Ethernet 2' -WakeOnMagicPacket Enabled"), ch)
        self.assertIn(ps("New-NetFirewallRule -Name 'vobank-wake-rdp-tailscale' -DisplayName "
                         "'vobank-wake RDP via Tailscale' -Direction Inbound -Action Allow -Protocol TCP "
                         "-LocalPort 3389 -RemoteAddress 100.64.0.0/10 -InterfaceAlias 'Tailscale' -Profile Any"), ch)
        self.assertIn(ps("Set-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -Enabled False"), ch)   # Public only
        k = ("HKLM", P.POWER_KEY, "HiberbootEnabled")
        self.assertEqual(self.reg.data[k], 0)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 0)
        self.assertEqual(self.reg.data[("HKLM", P.RDP_TCP_KEY, "UserAuthentication")], 1)
        sln = os.path.join(self.proj, "game.sln")
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], '"%s" "%s"' % (DEVENV, sln))

    def test_device_wake_argv_when_not_armed(self):
        self.sys.armed = ["HID Keyboard Device (004)"]
        self.call("setup", "--yes")
        self.assertIn([POWERCFG, "/deviceenablewake", DESC], self.sys.changes)

    def test_folder_when_zero_or_two_solutions(self):
        open(os.path.join(self.proj, "b.sln"), "w").close()
        self.assertEqual(P.solution_target(self.proj), self.proj)
        os.remove(os.path.join(self.proj, "b.sln"))
        os.remove(os.path.join(self.proj, "game.sln"))
        self.assertEqual(P.solution_target(self.proj), self.proj)

    def test_every_command_uses_an_absolute_path_from_windows_folders(self):
        self.call("setup", "--yes", "--project", self.proj)
        self.call("doctor")
        self.call("undo")
        self.assertTrue(self.sys.calls)
        for argv in self.sys.calls:
            self.assertTrue(os.path.isabs(argv[0]), argv)
            self.assertTrue(argv[0].lower().startswith((SYS32.lower(), PF.lower(), PF86.lower())), argv)
        self.assertIn(POWERSHELL, [a[0] for a in self.sys.calls])
        self.assertIn(POWERCFG, [a[0] for a in self.sys.calls])
        self.assertIn(TAILSCALE, [a[0] for a in self.sys.calls])
        self.assertIn(VSWHERE, [a[0] for a in self.sys.calls])

    def test_planted_tailscale_on_path_is_never_used(self):
        planted = os.path.join(self.tmp.name, "tailscale.cmd")
        open(planted, "w").close()
        with mock.patch.dict(os.environ, {"PATH": self.tmp.name + os.pathsep + os.environ.get("PATH", "")}):
            self.call("doctor")
        ts = [a[0] for a in self.sys.calls if "tailscale" in a[0].lower()]
        self.assertTrue(ts)
        self.assertEqual(set(ts), {TAILSCALE})

    def test_programfiles_x86_env_override_is_ignored(self):
        with mock.patch.dict(os.environ, {"ProgramFiles(x86)": r"C:\evil", "ProgramFiles": r"C:\evil",
                                          "windir": r"C:\evil", "SystemRoot": r"C:\evil"}):
            self.assertEqual(P.vswhere_path(), VSWHERE)
            self.assertEqual(winpaths.tailscale_exe(), TAILSCALE)
            self.assertEqual(winpaths.powershell_exe(), POWERSHELL)
            env = winpaths.clean_env()
            self.assertEqual(env["windir"], r"C:\Windows")
            self.assertEqual(env["ProgramFiles(x86)"], PF86)
            self.assertNotIn("evil", env["PATH"])
            self.call("setup", "--yes", "--project", self.proj)
        self.assertNotIn("evil", " ".join(a[0] for a in self.sys.calls))

    def test_devenv_must_be_under_program_files(self):
        for bad in (r"C:\evil\devenv.exe", PF + r"\..\evil\devenv.exe", "devenv.exe", PF + r"\VS\cmd.exe"):
            self.sys.__class__  # keep the fake; override only vswhere's answer
            with mock.patch.object(P, "_run", lambda a, bad=bad: (0, bad + "\n", "")):
                self.assertIsNone(P.find_devenv(), bad)

    def test_vscode_only_from_standard_absolute_locations(self):
        self.assertEqual(winpaths.vscode_candidates(r"C:\Users\me\AppData\Local"),
                         [PF + r"\Microsoft VS Code\bin\code.cmd",
                          r"C:\Users\me\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd"])
        with mock.patch.object(P.os.path, "isfile", lambda p: False):
            self.assertIsNone(P.find_code())

    def test_vscode_entry(self):
        with mock.patch.object(P, "find_code", lambda: r"C:\vs\Code.exe"):
            self.call("setup", "--yes", "--editor", "code", "--project", self.proj)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], '"C:\\vs\\Code.exe" "%s"' % self.proj)

    def test_undo_json_written_before_first_change(self):
        seen = []
        orig = self.sys.__call__
        order = []

        def spy(argv):
            if argv[-1].startswith(("Set-", "New-", "Remove-")) or argv[1].startswith("/deviceenable"):
                seen.append(self.undo_exists())
            return orig(argv)
        orig_set = self.reg.set

        def spy_set(*a):
            order.append(a[1:])
            if a[1] != P.UNDO_KEY:
                seen.append(self.undo_exists())
            orig_set(*a)
        self.reg.set = spy_set
        with mock.patch.object(P, "_run", spy):
            self.call("setup", "--yes", "--project", self.proj)
        self.assertTrue(seen and all(seen))
        doc = self.read_undo()
        self.assertEqual(doc["steps"]["fast_startup"]["HiberbootEnabled"], 1)
        self.assertEqual(doc["steps"]["wake_magic"], {"adapters": {"Ethernet 2": "Disabled"}})
        self.assertEqual(doc["steps"]["rdp"], {"fDenyTSConnections": 1, "UserAuthentication": 0})
        self.assertEqual(doc["steps"]["fw_stock"]["rules"]["RemoteDesktop-UserMode-In-TCP"]["profile"], "Public")
        self.assertEqual(order[0][:2], (P.UNDO_KEY, P.UNDO_VALUE))   # first write of all: the record
        self.assertIsInstance(order[0][2], str)

    def test_idempotent(self):
        self.call("setup", "--yes", "--project", self.proj)
        first = len(self.sys.changes)
        nwrites = len(self.reg.writes)
        before = self.read_undo_text()
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0)
        self.assertIn("nothing to change", out)
        self.assertEqual(len(self.sys.changes), first)
        self.assertEqual(len(self.reg.writes), nwrites)
        self.assertEqual(self.read_undo_text(), before)

    def test_already_set_values_skipped(self):
        self.sys.wol = "Enabled"
        self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")] = 0
        self.call("setup", "--yes")
        self.assertFalse([c for c in self.sys.changes if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertNotIn("fast_startup", self.read_undo()["steps"])
        self.assertFalse([w for w in self.reg.writes if w[3] == "HiberbootEnabled"])

    def test_dry_run_changes_nothing_and_needs_no_admin(self):
        self.admin = False
        rc, out = self.call("setup", "--dry-run", "--project", self.proj)
        self.assertEqual(rc, 0)
        self.assertIn("New-NetFirewallRule", out)
        self.assertIn("HiberbootEnabled", out)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])
        self.assertFalse(self.undo_exists())

    def test_non_admin_dry_run_prints_elevated_command_without_yes(self):
        self.admin = False
        with mock.patch.object(P, "_current_user", lambda: "PC\\alice"):
            rc, out = self.call("setup", "--dry-run", "--project", self.proj)
            want = P._elevated_command(["setup", "--project", self.proj])
        self.assertEqual(rc, 0)
        self.assertIn(want[0], out)
        self.assertIn(want[1], out)
        self.assertIn("--for-user", out)
        self.assertNotIn("--yes", out)
        self.assertIn("The full list, including the firewall and Remote Desktop steps, is shown at the [y/N] prompt "
                      "of that elevated run.", out)

    def test_admin_dry_run_prints_no_elevated_command(self):
        self.admin = True
        rc, out = self.call("setup", "--dry-run", "--project", self.proj)
        self.assertNotIn("elevated run", out)
        self.assertNotIn("Start-Process", out)

    def test_dry_run_with_unreadable_firewall_does_not_claim_rdp_on(self):
        self.admin = False

        def failing(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                return 1, "", "Access is denied."
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            rc, out = self.call("setup", "--dry-run", "--project", self.proj)
        self.assertEqual(rc, 0)
        self.assertNotIn("turn Remote Desktop on", out)
        self.assertIn("Remote Desktop: decided after the firewall check (needs an administrator prompt)", out)

    def test_non_admin_refused(self):
        self.admin = False
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 2)
        self.assertIn("Start-Process -Verb RunAs", out)
        self.assertIn('"vobank_wake" "setup" "--yes"', out)
        self.assertEqual(self.sys.changes, [])
        self.assertFalse(self.undo_exists())

    def test_confirmation_declined(self):
        with mock.patch("builtins.input", return_value="n"):
            rc, out = self.call("setup")
        self.assertEqual(rc, 1)
        self.assertEqual(self.sys.changes, [])
        self.assertFalse(self.undo_exists())

    def test_confirmation_accepted_shows_changes_first(self):
        with mock.patch("builtins.input", return_value="y"):
            rc, out = self.call("setup")
        self.assertEqual(rc, 0)
        self.assertIn("wake on magic packet", out)
        self.assertTrue(self.sys.changes)

    def test_wifi_only_warns(self):
        adapters = json.loads(self.sys.adapters)
        self.sys.adapters = json.dumps([adapters[1]])
        rc, out = self.call("setup", "--dry-run")
        self.assertIn("warn: no wired adapter found; using Wi-Fi adapter Wi-Fi", out)

    def test_wired_preferred_over_wifi(self):
        adapters = json.loads(self.sys.adapters)
        nic, wifi = P.pick_nic(adapters)
        self.assertEqual(nic["Name"], "Ethernet 2")
        self.assertFalse(wifi)

    def test_no_project_warns(self):
        rc, out = self.call("setup", "--dry-run")
        self.assertIn("no --project", out)


class UndoTests(Base):
    def test_round_trip(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
        self.sys.armed = ["HID Keyboard Device (004)"]
        orig_reg = dict(self.reg.data)
        orig_rules = json.loads(json.dumps(self.sys.rules))
        self.call("setup", "--yes", "--project", self.proj)
        self.assertNotEqual(self.reg.data, orig_reg)
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.system_data(), orig_reg)
        self.assertEqual(self.sys.wol, "Disabled")
        self.assertNotIn(DESC, self.sys.armed)
        self.assertEqual(self.sys.rules, orig_rules)
        self.assertFalse(self.undo_exists())
        done = [k for k in self.reg.data if k[2].startswith("undo-done-")]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0][:2], ("HKLM", P.UNDO_KEY))

    def test_undo_deletes_values_that_did_not_exist(self):
        del self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")]
        self.call("setup", "--yes", "--project", self.proj)
        self.call("undo")
        self.assertNotIn(("HKLM", P.POWER_KEY, "HiberbootEnabled"), self.reg.data)
        self.assertNotIn(("HKCU", P.RUN_KEY, P.RUN_VALUE), self.reg.data)

    def test_undo_dry_run_and_non_admin(self):
        self.call("setup", "--yes", "--project", self.proj)
        n = len(self.sys.changes)
        self.admin = False
        rc, out = self.call("undo")
        self.assertEqual(rc, 2)
        self.assertIn('"vobank_wake" "undo"', out)
        rc, out = self.call("undo", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.sys.changes), n)
        self.assertTrue(self.undo_exists())

    def test_nothing_to_undo(self):
        rc, out = self.call("undo")
        self.assertEqual(rc, 0)
        self.assertIn("nothing to undo", out)
        self.assertIn("HKLM", out)
        self.assertEqual(self.reg.writes, [])

    def test_undo_dry_run_with_no_record_reads_hklm_only(self):
        self.admin = False
        rc, out = self.call("undo", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("nothing to undo", out)
        self.assertEqual(self.reg.writes, [])
        self.assertEqual(self.sys.changes, [])

    def test_undo_with_one_stale_step_restores_the_rest_and_exits_1(self):
        self.call("setup", "--yes", "--project", self.proj)
        rec = self.read_undo()
        rec["steps"]["wake_magic"]["adapters"] = {"Renamed Adapter 7": "Disabled"}   # the card was renamed since setup
        self.write_undo(rec)
        before = len(self.sys.changes)
        rc, out = self.call("undo")
        self.assertEqual(rc, 1, out)
        self.assertIn("skipped step wake_magic", out)
        self.assertIn("Renamed Adapter 7", out)
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 1)   # the rest was restored
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)
        self.assertEqual(self.sys.wol, "Enabled")   # the stale step was left alone
        self.assertFalse([c for c in self.sys.changes[before:] if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertFalse(self.undo_exists())
        self.assertEqual(len([k for k in self.reg.data if k[2].startswith("undo-done-")]), 1)

    def test_stale_run_entry_step_does_not_delete_the_logon_entry(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = "keep me"
        self.write_undo({"version": 1, "steps": {"run_entry": {"value": "powershell -c calc"},
                                                 "fast_startup": {"HiberbootEnabled": 1}}})
        rc, out = self.call("undo")
        self.assertEqual(rc, 1)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], "keep me")
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 1)

    def test_undo_is_refused_when_every_step_is_invalid(self):
        self.write_undo({"version": 1, "steps": {"run_entry": {"value": "calc"}, "mystery": {}}})
        rc, out = self.call("undo")
        self.assertEqual(rc, 1)
        self.assertIn("refusing to undo", out)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])


class DoctorTests(Base):
    def test_parsing_fixtures(self):
        rep = P.run_doctor()
        by = {c["id"]: c for c in rep["checks"]}
        self.assertEqual(rep["info"]["mac"], "04:7c:16:5a:9e:2e")
        self.assertEqual(rep["info"]["lan_ip"], "192.168.0.17")
        self.assertEqual(rep["info"]["tailscale_ip"], "100.101.102.103")
        self.assertEqual(rep["info"]["tailscale_name"], "mypc.tail1234.ts.net")
        self.assertEqual(by["nic"]["status"], "ok")
        self.assertEqual(by["wake_magic"]["status"], "FAIL")
        self.assertEqual(by["wake_device"]["status"], "ok")
        self.assertEqual(by["fast_startup"]["status"], "FAIL")
        self.assertEqual(by["rdp"]["status"], "FAIL")
        self.assertEqual(by["nla"]["status"], "FAIL")
        self.assertEqual(by["firewall"]["status"], "FAIL")  # stock rule open on Public
        self.assertEqual(by["tailscale"]["status"], "ok")
        self.assertEqual(by["logon_entry"]["status"], "warn")

    def test_all_ok_after_setup(self):
        self.call("setup", "--yes", "--project", self.proj)
        rep = P.run_doctor()
        bad = [c for c in rep["checks"] if c["status"] != "ok"]
        self.assertEqual(bad, [])

    def test_doctor_is_read_only(self):
        self.call("doctor")
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])

    def test_text_output(self):
        rc, out = self.call("doctor")
        self.assertEqual(rc, 1)
        self.assertIn("ok    wired adapter Ethernet 2, MAC 04:7c:16:5a:9e:2e", out)
        self.assertIn("FAIL  fast startup is on", out)
        self.assertIn("      fix: ", out)
        self.assertIn("BIOS", out)

    def test_json_shape(self):
        rc, out = self.call("doctor", "--json")
        d = json.loads(out)
        self.assertEqual(set(d), {"windows", "admin", "checks", "info", "bios"})
        self.assertTrue(d["windows"])
        for c in d["checks"]:
            self.assertEqual(set(c), {"id", "status", "what", "fix"})
            self.assertIn(c["status"], ("ok", "warn", "FAIL"))
        self.assertEqual(set(d["info"]), {"adapter", "mac", "lan_ip", "tailscale_ip", "tailscale_name"})

    def test_degrades_without_admin(self):
        def failing(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                return 1, "", "Get-NetFirewallPortFilter : Access is denied.\nmore"
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            rep = P.run_doctor()
        fw = [c for c in rep["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertIn("Access is denied", fw["what"])
        self.assertNotIn("\n", fw["what"])

    def test_tailscale_missing(self):
        self.sys.tailscale = False
        rep = P.run_doctor()
        ts = [c for c in rep["checks"] if c["id"] == "tailscale"][0]
        self.assertEqual(ts["status"], "FAIL")

    def test_wifi_only_warns(self):
        self.sys.adapters = json.dumps([json.loads(self.sys.adapters)[1]])
        rep = P.run_doctor()
        self.assertEqual(rep["checks"][0]["status"], "warn")
        self.assertIn("Wi-Fi", rep["checks"][0]["what"])

    def test_non_windows(self):
        with mock.patch.object(P, "_is_windows", lambda: False):
            rc, out = self.call("doctor")
            self.assertEqual(rc, 0)
            self.assertIn("Windows-only", out)
            self.assertEqual(self.call("setup")[0], 2)
            self.assertEqual(self.call("undo")[0], 2)
        self.assertEqual(self.sys.calls, [])


class FirewallTests(Base):
    def rule(self, **kw):
        r = {"Name": "x", "Display": "x", "Profile": "Any", "Protocol": "TCP", "LocalPort": "3389",
             "Remote": "Any", "Program": "Any", "Service": "Any", "Interface": "Any"}
        r.update(kw)
        return r

    def test_reaches_rdp(self):
        self.assertTrue(P.reaches_rdp(self.rule()))
        self.assertTrue(P.reaches_rdp(self.rule(Protocol="UDP")))
        self.assertTrue(P.reaches_rdp(self.rule(Protocol="Any", LocalPort="Any")))
        self.assertTrue(P.reaches_rdp(self.rule(LocalPort="3000-4000")))
        self.assertTrue(P.reaches_rdp(self.rule(LocalPort="80,443,3389")))
        self.assertTrue(P.reaches_rdp(self.rule(LocalPort="Any")))
        self.assertFalse(P.reaches_rdp(self.rule(LocalPort="3390-4000")))
        self.assertFalse(P.reaches_rdp(self.rule(LocalPort="RPC")))
        self.assertFalse(P.reaches_rdp(self.rule(Protocol="ICMPv4", LocalPort="Any")))
        # a port-Any rule tied to one program is not a general way in
        self.assertFalse(P.reaches_rdp(self.rule(LocalPort="Any", Program=r"C:\app.exe")))

    def test_only_rules_that_can_reach_remote_desktop_count(self):
        R = self.rule
        user = "S-1-5-21-1-2-3-1001"
        # owner-scoped (Store, Start, Windows Security ...) and package rules never reach RDP
        self.assertEqual(P.reach(R(Owner=user, Program="Any", LocalPort="Any")), P.NO)
        self.assertEqual(P.reach(R(Owner=user)), P.NO)
        self.assertEqual(P.reach(R(Package="S-1-15-2-1-2-3")), P.NO)
        # program / service must be Any, System or svchost-TermService
        self.assertEqual(P.reach(R(Program=r"C:\Program Files\App\app.exe")), P.NO)
        self.assertEqual(P.reach(R(Program="%SystemRoot%\\system32\\svchost.exe", Service="TermService")), P.YES)
        self.assertEqual(P.reach(R(Program="%SystemRoot%\\system32\\svchost.exe", Service="termservice")), P.YES)
        self.assertEqual(P.reach(R(Program="%SystemRoot%\\system32\\svchost.exe", Service="Ssdpsrv")), P.NO)
        self.assertEqual(P.reach(R(Program="System")), P.NO)   # System is not the TermService listener
        self.assertEqual(P.reach(R(Program="Any", Service="TermService")), P.YES)
        self.assertEqual(P.reach(R(Program="Any", Service="dhcp")), P.NO)
        # a port Any rule reaches RDP unless a specific other program/service ties it down
        self.assertEqual(P.reach(R(LocalPort="Any")), P.YES)
        self.assertEqual(P.reach(R(LocalPort="Any", Program="System")), P.NO)
        # a rule that only listens on Tailscale addresses of this PC (Tailscale-In) is fine
        for la in ("100.101.102.103", "100.64.0.0/10", "100.64.0.1,100.100.0.5", "fd7a:115c:a1e0::/48",
                   "100.64.0.0/255.192.0.0"):
            self.assertEqual(P.reach(R(LocalAddress=la)), P.NO, la)
        for la in ("Any", "", "192.168.0.5", "100.101.102.103,192.168.0.5", "100.128.0.1"):
            self.assertEqual(P.reach(R(LocalAddress=la)), P.YES, la)
        self.assertEqual(P.reach(R(LocalPort="Any", Service="TermService")), P.YES)
        self.assertEqual(P.reach(R(LocalPort="Any", Service="dhcp")), P.NO)
        # explicit port forms
        for spec in ("3389", "3000-4000", "80,3389,443", "3389,5000"):
            self.assertEqual(P.reach(R(LocalPort=spec)), P.YES, spec)
        for spec in ("3388", "3390-4000", "RPC", "IPHTTPSIn"):
            self.assertEqual(P.reach(R(LocalPort=spec)), P.NO, spec)

    def test_rule_with_missing_port_filter_is_unknown_not_a_fail(self):
        r = self.rule(HasPort=False, LocalPort="", Protocol="")
        self.assertEqual(P.reach(r), P.UNKNOWN)
        self.assertEqual(P.reach(dict(r, Owner="S-1-5-18")), P.NO)   # excluded by data that is there
        self.assertEqual(P.reach(dict(r, Program=r"C:\x.exe")), P.NO)
        self.sys.rules = [dict(r, Name="Mystery", Display="Mystery rule", Profile="Public")]
        self.call("setup", "--yes")
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertIn("Mystery rule", fw["what"])
        self.assertIn("could not be checked", fw["what"])

    def test_rule_bound_to_tailscale_adapter_is_fine(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Bound", Profile="Public", Interface="Tailscale"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "ok")
        self.assertNotIn("Bound", fw["what"])

    def test_certain_public_rule_still_fails(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Svc 3389", Profile="Public",
                                        Program="%SystemRoot%\\system32\\svchost.exe", Service="TermService"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Svc 3389", fw["what"])

    def test_real_get_netfirewallrule_output_of_a_windows_11_pc_has_no_fail(self):
        """tests/fixtures/firewall_real.json is the read-only output of the doctor's query (non-administrator, so the
        port/address/interface filters were denied and are missing: every rule left is at most 'unknown')."""
        real = json.loads(fixture("firewall_real.json"))
        self.assertGreater(len(real), 100)
        self.assertTrue([r for r in real if r["Owner"]])   # Store, Start, Windows Security ... are owner-scoped
        self.sys.rules = real
        rules, why = P.read_firewall()
        self.assertIsNone(why)
        self.assertEqual([r for r in rules if r["Reach"] == P.YES], [])
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertNotEqual(fw["status"], "FAIL", fw["what"])
        self.assertLess(len(rules), len(real) // 4)   # owner-scoped and program-bound rules are not even listed
        for name in ("Windows Media Player", "Start", "Microsoft Store"):
            self.assertNotIn(name, fw["what"])

    def test_service_termservice_port_any_rule_is_a_fail(self):
        self.sys.rules = [self.rule(Name="Allow-RDP-svc", Display="Allow-RDP-svc", LocalPort="Any",
                                    Service="TermService", Protocol="Any")]
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Allow-RDP-svc", fw["what"])

    def test_firewall_query_reads_the_active_store(self):
        self.assertEqual(P.FIREWALL_PS.count("-PolicyStore ActiveStore"), 7)

    def test_real_fixture_with_the_stock_rdp_rules_added(self):
        """The stock Windows 11 firewall plus the real RDP rules open on Public: exactly those are the FAIL."""
        real = json.loads(fixture("firewall_real.json"))
        self.sys.rules = real + json.loads(fixture("firewall.json"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Remote Desktop - User Mode (TCP-In)", fw["what"])
        self.assertNotIn("Microsoft Store", fw["what"])

    def test_remote_inside_tailscale(self):
        self.assertTrue(P.is_tailscale_only("100.64.0.0/10"))
        self.assertTrue(P.is_tailscale_only("100.101.102.103,100.64.0.0/255.192.0.0"))
        self.assertTrue(P.is_tailscale_only("100.64.0.1-100.64.0.9"))
        self.assertFalse(P.is_tailscale_only("100.64.0.0/10,192.168.0.0/16"))
        self.assertFalse(P.is_tailscale_only("100.0.0.0/8"))
        self.assertFalse(P.is_tailscale_only("LocalSubnet"))

    def test_read_firewall_filters_by_reach(self):
        self.sys.rules = [self.rule(Name="a", LocalPort="22"), self.rule(Name="b", Protocol="UDP", LocalPort="3000-4000")]
        rules, why = P.read_firewall()
        self.assertEqual([r["Name"] for r in rules], ["b"])

    def test_setup_disables_tcp_and_udp_stock_rules_and_turns_rdp_on(self):
        self.sys.rules = stock_rules("Any")
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 0, out)   # the stock rules are disabled, the Tailscale-only rule replaces them
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 0)
        self.assertFalse(any(r["Name"].startswith("RemoteDesktop-") for r in self.sys.rules))   # fake: disabled = gone
        rec = self.read_undo()["steps"]["fw_stock"]["rules"]
        self.assertEqual({n: v["profile"] for n, v in rec.items()},
                         {"RemoteDesktop-UserMode-In-TCP": "Any", "RemoteDesktop-UserMode-In-UDP": "Any"})

    def test_doctor_flags_foreign_range_rule_on_public(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Dev ports", Protocol="UDP", LocalPort="3000-4000",
                                        Profile="Public"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Dev ports", fw["what"])

    def test_doctor_flags_foreign_lan_rule_as_fail(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Lan thing", Profile="Private", LocalPort="Any",
                                        Protocol="Any"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")   # any profile counts: setup refuses rdp for it too
        self.assertIn("Lan thing", fw["what"])

    def test_setup_warns_about_foreign_rules_it_does_not_touch(self):
        self.sys.rules.append(self.rule(Name="Foreign", Display="Dev ports", LocalPort="3000-4000", Profile="Public"))
        rc, out = self.call("setup", "--yes")
        self.assertIn("Dev ports", out)
        self.assertTrue(all("Foreign" not in c[-1] for c in self.sys.changes))

    def test_our_rule_needs_interface_binding(self):
        self.call("setup", "--yes")
        ours = [r for r in self.sys.rules if r["Name"] == P.RULE_NAME][0]
        ours["Interface"] = "Any"
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertIn("not bound", fw["what"])
        n = len(self.sys.changes)
        self.call("setup", "--yes")   # recreates it with the binding
        self.assertGreater(len(self.sys.changes), n)
        self.assertEqual([r for r in self.sys.rules if r["Name"] == P.RULE_NAME][0]["Interface"], "Tailscale")

    def test_no_tailscale_adapter_refuses_rdp_and_firewall(self):
        self.sys.ts_adapter = False
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("Install Tailscale first", out)
        self.assertFalse([c for c in self.sys.changes if "NetFirewall" in c[-1]])
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 0)   # other steps still run

    def test_unreadable_firewall_fails_closed(self):
        def failing(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                return 1, "", "Access is denied.\nmore"
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 1)
        self.assertIn("Access is denied", out)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])
        self.assertFalse(self.undo_exists())

    def test_doctor_does_not_claim_admin_is_needed_when_the_read_worked(self):
        self.admin = False
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertNotIn("administrator", fw["what"] + (fw["fix"] or ""))
        self.assertEqual(fw["status"], "FAIL")   # a real answer, not a "not checked"

    def test_doctor_other_read_failure_does_not_say_admin(self):
        def failing(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                return 1, "", "The CIM service is not running."
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertNotIn("administrator", fw["what"])
        self.assertIn("CIM service", fw["what"])

    def test_doctor_without_admin_says_not_checked_with_command(self):
        self.admin = False

        def denied(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                return 1, "", "Get-NetFirewallPortFilter : Access is denied."
            return self.sys(argv)
        with mock.patch.object(P, "_run", denied):
            fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertIn("not checked (needs an administrator prompt)", fw["what"])
        self.assertIn("Start-Process -Verb RunAs", fw["fix"])
        self.assertIn('"vobank_wake" "doctor"', fw["fix"])


class InjectionAndUndoTrust(Base):
    PAYLOAD = "Eth\u2019; Write-Output INJECTED; \u2018"

    def test_q_doubles_every_quote_character(self):
        for ch in "'\u2018\u2019\u201a\u201b":
            self.assertEqual(P._q("a" + ch + "b"), "'a" + ch + ch + "b'")
        self.assertEqual(P._q(self.PAYLOAD), "'Eth\u2019\u2019; Write-Output INJECTED; \u2018\u2018'")
        with self.assertRaises(ValueError):
            P._q("a\x00b")

    def test_payload_adapter_name_stays_inside_the_quotes(self):
        adapters = json.loads(self.sys.adapters)
        adapters[0]["Name"] = self.PAYLOAD
        self.sys.adapters = json.dumps(adapters)
        self.call("setup", "--yes")
        scripts = [c[-1] for c in self.sys.changes if c[-1].startswith("Set-NetAdapterPowerManagement")]
        self.assertEqual(scripts, ["Set-NetAdapterPowerManagement -Name 'Eth\u2019\u2019; Write-Output INJECTED; "
                                   "\u2018\u2018' -WakeOnMagicPacket Enabled"])

    def good(self, **steps):
        return {"version": 1, "steps": steps}

    def refuses(self, doc, text=None):
        self.write_undo(doc)
        rc, out = self.call("undo")
        self.assertEqual(rc, 1, out)
        self.assertIn("refusing to undo", out)
        if text:
            self.assertIn(text, out)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])
        self.assertTrue(self.undo_exists())

    def test_refuses_tampered_values(self):
        self.refuses(self.good(wake_magic={"adapters": {"Ethernet 2": "Enabled; calc"}}), "unexpected value")
        self.refuses(self.good(wake_magic={"adapters": {"Nope 9": "Disabled"}}), "does not exist")
        self.refuses(self.good(wake_magic={"adapters": {self.PAYLOAD: "Disabled"}}), "does not exist")
        self.refuses(self.good(wake_device={"devices": {"Evil": False}}), "not a network adapter")
        self.refuses(self.good(wake_device={"devices": {DESC: "yes"}}), "true or false")
        self.refuses(self.good(fast_startup={"HiberbootEnabled": 7}), "0 or 1")
        self.refuses(self.good(fast_startup={"HiberbootEnabled": True}), "0 or 1")
        self.refuses(self.good(rdp={"fDenyTSConnections": 0, "UserAuthentication": "1"}), "UserAuthentication")
        self.refuses(self.good(fw_stock={"rules": {"x'; calc; '": {"profile": "Any", "enabled": True}}}),
                     "bad rule entry")
        self.refuses(self.good(fw_stock={"rules": {"RemoteDesktop-UserMode-In-TCP": {"profile": "Any;calc",
                                                    "enabled": True}}}), "bad rule entry")
        self.refuses(self.good(fw_stock={"rules": {"RemoteDesktop-UserMode-In-TCP": {"profile": "Any",
                                                    "enabled": 1}}}), "bad rule entry")
        self.refuses(self.good(run_entry={"value": "powershell -c calc"}), "logon entry")
        self.refuses(self.good(mystery={}), "unknown step")
        self.refuses({"version": 2, "steps": {}}, "version 1")

    def test_valid_profiles_accepted(self):
        for prof in ("Any", "Domain,Private", "Public", "Domain,Private,Public"):
            doc = self.good(fw_stock={"rules": {"RemoteDesktop-UserMode-In-UDP": {"profile": prof,
                                                 "enabled": True}}})
            self.assertEqual(P.validate_undo(doc, None), [], prof)

    def test_record_is_a_reg_sz_json_value_under_hklm_written_before_any_change(self):
        self.call("setup", "--yes")
        first = self.reg.writes[0]
        self.assertEqual(first[:4], ("set", "HKLM", P.UNDO_KEY, P.UNDO_VALUE))
        self.assertEqual(P.UNDO_KEY, r"SOFTWARE\Vobank\vobank-wake")
        self.assertIsInstance(first[4], str)
        self.assertEqual(json.loads(first[4])["version"], 1)

    def test_setup_does_not_touch_programdata_or_icacls(self):
        pd = os.path.join(self.tmp.name, "ProgramData")
        with mock.patch.dict(os.environ, {"ProgramData": pd, "LOCALAPPDATA": self.tmp.name}):
            self.call("setup", "--yes")
            self.call("undo")
        self.assertFalse(os.path.exists(pd))   # FakeSystem raises AssertionError on any icacls call

    def test_planted_programdata_file_or_junction_is_ignored(self):
        pd = os.path.join(self.tmp.name, "ProgramData", "vobank-wake")
        os.makedirs(pd)
        planted = os.path.join(pd, "undo.json")
        with open(planted, "w", encoding="utf-8") as f:
            json.dump(self.good(fast_startup={"HiberbootEnabled": 0}, run_entry={"value": '"x.exe" "y"'}), f)
        with mock.patch.dict(os.environ, {"ProgramData": os.path.join(self.tmp.name, "ProgramData")}):
            self.call("setup", "--yes")
            self.assertEqual(self.read_undo()["steps"]["fast_startup"]["HiberbootEnabled"], 1)   # real value
            self.assertNotIn("run_entry", self.read_undo()["steps"])
            self.call("undo")
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 1)
        with open(planted, encoding="utf-8") as f:
            self.assertIn('x.exe', f.read())   # never read, never touched

    def test_first_recorded_value_wins_from_an_existing_hklm_record(self):
        self.write_undo(self.good(fast_startup={"HiberbootEnabled": 0}))
        self.call("setup", "--yes")
        steps = self.read_undo()["steps"]
        self.assertEqual(steps["fast_startup"], {"HiberbootEnabled": 0})   # kept: the registry record is trusted
        self.assertIn("rdp", steps)   # and merged with the new steps

    def test_dry_run_undo_reads_hklm_read_only(self):
        self.write_undo(self.good(fast_startup={"HiberbootEnabled": 1}))
        self.admin = False
        rc, out = self.call("undo", "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("restore fast startup", out)
        self.assertEqual(self.reg.writes, [])
        self.assertTrue(self.undo_exists())

    def test_invalid_or_non_json_previous_record_refuses_setup_and_is_kept(self):
        for raw in (json.dumps(self.good(run_entry={"value": 5})), "not json {", json.dumps([1])):
            self.reg.data[self.UNDO_REG] = raw
            before = dict(self.reg.data)
            rc, out = self.call("setup", "--yes", "--project", self.proj)
            self.assertEqual(rc, 1, out)
            self.assertIn("reg delete", out)
            self.assertEqual(self.reg.data, before)
            self.assertEqual(self.sys.changes, [])

    def test_old_run_value_of_any_shape_is_restored_verbatim_through_the_registry(self):
        old = r'"C:\Users\me\code.cmd" "proj"'
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = old
        self.assertEqual(self.call("setup", "--yes", "--project", self.proj)[0], 0)
        self.assertEqual(self.read_undo()["steps"]["run_entry"]["value"], old)
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], old)


class UnknownValues(Base):
    def test_unreadable_values_are_skipped_and_never_guessed(self):
        orig = self.reg.get

        def get(hive, path, name):
            if name in ("HiberbootEnabled", "fDenyTSConnections"):
                raise PermissionError("denied")
            return orig(hive, path, name)
        self.reg.get = get
        rc, out = self.call("setup", "--yes")
        self.assertIn("HiberbootEnabled could not be read", out)
        self.assertIn("left unchanged", out)
        self.assertFalse([w for w in self.reg.writes if w[3] in ("HiberbootEnabled", "fDenyTSConnections")])
        self.assertEqual([w[3] for w in self.sys_writes()], ["UserAuthentication"])
        steps = self.read_undo()["steps"]
        self.assertEqual(steps["fast_startup"], {"HiberbootEnabled": P.UNKNOWN})
        self.assertEqual(steps["rdp"], {"fDenyTSConnections": P.UNKNOWN, "UserAuthentication": 0})

    def test_unreadable_wake_setting_is_not_changed(self):
        def failing(argv):
            if "Get-NetAdapterPowerManagement" in argv[-1] and argv[-1].startswith("[Console]"):
                return 1, "", "no data"
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            rc, out = self.call("setup", "--yes")
        self.assertIn("could not read the wake setting", out)
        self.assertFalse([c for c in self.sys.changes if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertEqual(self.read_undo()["steps"]["wake_magic"]["adapters"], {"Ethernet 2": P.UNKNOWN})

    def test_unreadable_wake_armed_list_is_not_changed(self):
        def failing(argv):
            if argv[0] == POWERCFG and argv[1] == "/devicequery":
                return 1, "", "powercfg failed"
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            self.call("setup", "--yes")
        self.assertFalse([c for c in self.sys.changes if c[0] == POWERCFG])
        self.assertEqual(self.read_undo()["steps"]["wake_device"]["devices"], {DESC: P.UNKNOWN})

    def test_undo_skips_unknown_and_unsupported_with_warning(self):
        doc = {"version": 1, "steps": {
            "wake_magic": {"adapters": {"Ethernet 2": "Unsupported"}},
            "wake_device": {"devices": {DESC: P.UNKNOWN}},
            "fast_startup": {"HiberbootEnabled": P.UNKNOWN},
            "rdp": {"fDenyTSConnections": P.UNKNOWN, "UserAuthentication": 0},
            "run_entry": {"value": P.UNKNOWN}}}
        self.write_undo(doc)
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = "keep"
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("warn: skipped"), 5)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], "keep")
        self.assertEqual([w[3] for w in self.sys_writes() if w[0] == "set"], ["UserAuthentication"])
        self.assertFalse([c for c in self.sys.changes if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertFalse([c for c in self.sys.changes if c[0] == POWERCFG])


class ElevatedAndProject(Base):
    ROOT = r"C:\Users\O'Brien\my plugins & (x)\wake"
    EXE = r"C:\Program Files\Python 3\python.exe"
    PROJ = r"C:\My 'Proj' & ^ <a> | b\x"

    def elevated(self, args, root=None, exe=None):
        with mock.patch.object(P, "_package_root", lambda: root or self.ROOT), \
                mock.patch.object(P.sys, "executable", exe or self.EXE), \
                mock.patch.object(P, "_current_user", lambda: "PC\\alice"):
            return P._elevated_command(args)

    def test_elevated_command_changes_folder_itself_and_quotes_every_argument(self):
        ps, cmdline = self.elevated(["setup", "--project", self.PROJ, "--yes"])
        want = ('cd /d "C:\\Users\\O\'Brien\\my plugins & (x)\\wake" && "C:\\Program Files\\Python 3\\python.exe" '
                '"-E" "-s" "-m" "vobank_wake" "setup" "--project" "C:\\My \'Proj\' & ^ <a> | b\\x" "--yes" "--for-user" "PC\\alice"')
        self.assertEqual(cmdline, want)
        self.assertNotIn("-WorkingDirectory", ps)   # an elevated cmd would ignore it
        self.assertEqual(ps, "Start-Process -Verb RunAs -FilePath cmd.exe -ArgumentList '/d', '/v:off', '/k', '%s'"
                         % want.replace("'", "''"))
        self.assertIn("O''Brien", ps)
        self.assertIn("''Proj''", ps)

    def test_elevated_command_doubles_every_single_quote_character(self):
        ps, _ = self.elevated(["setup", "--project", "C:\\a\u2018b\u2019c\u201ad\u201be"])
        for ch in "\u2018\u2019\u201a\u201b":
            self.assertIn(ch + ch, ps)

    def test_elevated_command_trailing_backslash_and_unsafe_paths(self):
        _, cmdline = self.elevated(["setup", "--project", "C:\\"])
        self.assertIn('"--project" "C:\\\\" ', cmdline)   # CommandLineToArgvW: backslashes doubled
        with self.assertRaises(P.SetupError):
            self.elevated(["setup", "--project", 'C:\\a"b'])
        with self.assertRaises(P.SetupError):
            self.elevated(["setup"], exe='C:\\py"thon.exe')
        with self.assertRaises(P.SetupError):
            self.elevated(["setup"], root='C:\\a"b')
        with self.assertRaises(P.SetupError):
            self.elevated(["setup", "--project", "C:\\%PATH%\\x"])

    def test_non_admin_setup_with_a_quote_in_the_path_prints_no_command(self):
        self.admin = False
        with mock.patch.object(P, "resolve_project", lambda p: 'C:\\a"b'):
            rc, out = self.call("setup", "--project", "x")
        self.assertEqual(rc, 2)
        self.assertNotIn("Start-Process", out)
        self.assertIn("double quote", out)

    def test_non_admin_setup_prints_absolute_project_in_command(self):
        self.admin = False
        rc, out = self.call("setup", "--project", self.proj)
        self.assertEqual(rc, 2)
        self.assertIn("Start-Process -Verb RunAs", out)
        self.assertIn("cd /d", out)
        self.assertNotIn("-WorkingDirectory", out)
        self.assertIn(self.proj.replace("'", "''"), out)

    def test_relative_project_resolved_against_launcher_cwd(self):
        with mock.patch.dict(os.environ, {"VOBANK_WAKE_CWD": self.tmp.name}):
            rc, out = self.call("setup", "--dry-run", "--project", "proj")
        self.assertEqual(rc, 0, out)
        self.assertIn(os.path.join(self.proj, "game.sln"), out)

    def test_missing_project_refused(self):
        with mock.patch.dict(os.environ, {"VOBANK_WAKE_CWD": self.tmp.name}):
            rc, out = self.call("setup", "--dry-run", "--project", "nope")
        self.assertEqual(rc, 1)
        self.assertIn("project path does not exist", out)
        self.assertEqual(self.sys.calls, [])

    def test_bad_launcher_cwd_refused(self):
        with mock.patch.dict(os.environ, {"VOBANK_WAKE_CWD": "relative/dir"}):
            rc, out = self.call("setup", "--dry-run", "--project", "proj")
        self.assertEqual(rc, 1)
        self.assertIn("VOBANK_WAKE_CWD", out)

    def test_launchers_export_the_original_folder_before_cd(self):
        root = os.path.join(os.path.dirname(__file__), "..", "launcher")
        for name, cd in (("vobank-wake", 'cd "$here"'), ("vobank-wake.cmd", "cd /d")):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("VOBANK_WAKE_CWD", text, name)
            self.assertLess(text.index("VOBANK_WAKE_CWD"), text.index(cd), name)


class HelperTests(unittest.TestCase):
    def test_tailscale_only(self):
        self.assertTrue(P.is_tailscale_only("100.64.0.0/10"))
        self.assertFalse(P.is_tailscale_only("Any"))
        self.assertFalse(P.is_tailscale_only(""))

    def test_quote(self):
        self.assertEqual(P._q("a'b"), "'a''b'")


if __name__ == "__main__":
    unittest.main()


class Round4(Base):
    def rule(self, **kw):
        r = {"Name": "x", "Display": "x", "Profile": "Any", "Protocol": "TCP", "LocalPort": "3389",
             "Remote": "Any", "LocalAddress": "Any", "Program": "Any", "Service": "Any", "Interface": "Any"}
        r.update(kw)
        return r

    def plan_ids(self, project=None):
        steps, warns = P.build_plan(project, "vs")
        return [s["id"] for s in steps], warns

    def test_foreign_allow_rdp_rule_refuses_the_rdp_step_only(self):
        self.sys.rules.append(self.rule(Name="AllowRDP", Display="Allow RDP"))
        ids, warns = self.plan_ids()
        self.assertNotIn("rdp", ids)
        self.assertIn("fast_startup", ids)
        self.assertIn("fw_rule", ids)
        text = "\n".join(warns)
        self.assertIn(P.REFUSED, text)
        self.assertIn("Allow RDP", text)
        self.assertIn("Disable-NetFirewallRule -Name 'AllowRDP'", text)
        self.assertIn("Set-NetFirewallRule -Name 'AllowRDP' -RemoteAddress 100.64.0.0/10", text)
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)   # RDP stays off
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 0)   # the rest ran

    def test_skipped_unexpected_stock_rule_still_blocks(self):
        self.sys.rules.append(self.rule(Name="RemoteDesktop-Odd name", Display="Odd", Profile="Public"))
        ids, warns = self.plan_ids()
        self.assertNotIn("rdp", ids)
        text = "\n".join(warns)
        self.assertIn("left unchanged", text)
        self.assertIn("Odd", text)

    def test_rule_bound_to_tailscale_does_not_refuse(self):
        self.sys.rules.append(self.rule(Name="TS", Interface="Tailscale"))
        self.sys.rules.append(self.rule(Name="TS-In", LocalAddress="100.101.102.103"))
        self.assertIn("rdp", self.plan_ids()[0])

    def test_dump_script_reads_what_the_audit_reads(self):
        path = os.path.join(os.path.dirname(__file__), "..", "tools", "dump-firewall.ps1")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("ActiveStore", text)
        self.assertNotRegex(text, r"(?i)\b(Set|New|Remove|Enable|Disable)-NetFirewall")
        for field in ("Name", "Display", "Profile", "Owner", "Package", "Protocol", "LocalPort", "Remote",
                      "LocalAddress", "Program", "Service", "Interface", "HasPort", "HasApp", "HasSvc"):
            self.assertIn(field + " =", text.replace("  ", " "), field)
            self.assertIn(field + "=", P.FIREWALL_PS)

    def test_merge_is_per_value(self):
        ex = {"Ethernet 2": "Disabled"}
        P.save_undo([{"id": "rdp", "old": {"fDenyTSConnections": P.UNKNOWN, "UserAuthentication": 0}},
                     {"id": "wake_magic", "old": {"adapters": ex}}])
        P.save_undo([{"id": "rdp", "old": {"fDenyTSConnections": 1, "UserAuthentication": 1}},
                     {"id": "wake_magic", "old": {"adapters": {"Ethernet 3": "Enabled", "Ethernet 2": "Enabled"}}},
                     {"id": "fw_stock", "old": {"rules": {"RemoteDesktop-A": {"profile": "Any", "enabled": True}}}}])
        P.save_undo([{"id": "rdp", "old": {"fDenyTSConnections": P.UNKNOWN, "UserAuthentication": 1}},
                     {"id": "fw_stock", "old": {"rules": {"RemoteDesktop-B": {"profile": "Public", "enabled": True}}}}])
        st = self.read_undo()["steps"]
        self.assertEqual(st["rdp"], {"fDenyTSConnections": 1, "UserAuthentication": 0})
        self.assertEqual(st["wake_magic"]["adapters"], {"Ethernet 2": "Disabled", "Ethernet 3": "Enabled"})
        self.assertEqual(sorted(st["fw_stock"]["rules"]), ["RemoteDesktop-A", "RemoteDesktop-B"])

    def test_undo_restores_per_item(self):
        self.write_undo({"version": 1, "steps": {"wake_magic": {"adapters": {"Ethernet 2": "Disabled"}},
                                                 "rdp": {"fDenyTSConnections": 1, "UserAuthentication": P.UNKNOWN}}})
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.sys.wol, "Disabled")
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)
        self.assertEqual(self.reg.data[("HKLM", P.RDP_TCP_KEY, "UserAuthentication")], 0)   # unknown: untouched

    def test_save_undo_refuses_an_invalid_merged_record(self):
        with self.assertRaises(P.SetupError):
            P.save_undo([{"id": "wake_magic", "old": {"adapters": {"Eth\nx": "Disabled"}}}])
        self.assertFalse(self.undo_exists())

    def test_run_value_regex_accepts_what_setup_writes(self):
        for v in ('"code" "C:\\proj"', r'"C:\Users\me\AppData\Local\Programs\Microsoft VS Code\bin\code.cmd" "C:\p"',
                  r'"C:\VS\devenv.exe" "C:\p\a.sln"'):
            self.assertTrue(P.RUN_VALUE_RE.fullmatch(v), v)
        self.assertFalse(P.RUN_VALUE_RE.fullmatch("powershell -c calc"))

    def test_code_editor_with_bare_command_does_not_break_later_setups(self):
        with mock.patch.object(P, "find_code", lambda: "code"):
            self.assertEqual(self.call("setup", "--yes", "--project", self.proj, "--editor", "code")[0], 0)
            self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], '"code" "%s"' % self.proj)
            self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")] = 1   # something to do again
            rc, out = self.call("setup", "--yes", "--project", self.proj, "--editor", "code")
            self.assertEqual(rc, 0, out)
        self.assertEqual(self.call("undo")[0], 0)
        self.assertNotIn(("HKCU", P.RUN_KEY, P.RUN_VALUE), self.reg.data)   # ours: undo deletes it

    def test_unrestorable_existing_logon_value_is_left_alone_and_recorded_unknown(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = "powershell -c calc"
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], "powershell -c calc")
        self.assertEqual(self.read_undo()["steps"]["run_entry"], {"value": P.UNKNOWN})
        self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")] = 1
        self.assertEqual(self.call("setup", "--yes", "--project", self.proj)[0], 0)   # later setups still work

    def test_setup_says_which_account_gets_the_sign_in_entry(self):
        with mock.patch.object(P, "_current_user", lambda: "alice"):
            rc, out = self.call("setup", "--dry-run", "--project", self.proj)
        self.assertIn("sign-in entry is written for the account alice", out)

    def test_other_elevated_account_skips_the_sign_in_entry(self):
        with mock.patch.object(P, "_current_user", lambda: "PC\\admin2"):
            rc, out = self.call("setup", "--yes", "--project", self.proj, "--for-user", "PC\\alice")
        self.assertEqual(rc, 1)
        self.assertIn("--logon-only", out)
        self.assertNotIn(("HKCU", P.RUN_KEY, P.RUN_VALUE), self.reg.data)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 0)   # the rest ran
        with mock.patch.object(P, "_current_user", lambda: "pc\\Alice"):   # same account (case-insensitive)
            self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")] = 1
            self.assertEqual(self.call("setup", "--yes", "--project", self.proj, "--for-user", "PC\\alice")[0], 0)
        self.assertIn(("HKCU", P.RUN_KEY, P.RUN_VALUE), self.reg.data)

    def test_logon_only_needs_no_admin_and_uses_hkcu(self):
        self.admin = False
        rc, out = self.call("setup", "--logon-only", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        self.assertIn("devenv.exe", self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)])
        self.assertEqual([w for w in self.reg.writes if w[1] == "HKLM"], [])
        self.assertEqual(self.sys.changes, [])
        self.assertNotIn(("HKCU", P.UNDO_KEY, P.UNDO_VALUE), self.reg.data)
        rec = json.loads(self.reg.data[("HKCU", P.UNDO_KEY, P.LOGON_UNDO_VALUE)])
        self.assertEqual(rec, {"run_entry": {"value": None, "wrote": '"%s" "%s"' % (
            DEVENV, os.path.join(self.proj, "game.sln"))}})
        rc, out = self.call("undo", "--logon-only")
        self.assertEqual(rc, 0, out)
        self.assertNotIn(("HKCU", P.RUN_KEY, P.RUN_VALUE), self.reg.data)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.call("setup", "--logon-only", "--yes")[0], 1)   # needs --project

    LOGON_REC = ("HKCU", P.UNDO_KEY, P.LOGON_UNDO_VALUE)

    def test_logon_undo_refuses_a_planted_full_record(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
        planted = {"run_entry": {"value": None}, "rdp": {"fDenyTSConnections": 1, "UserAuthentication": 1},
                   "fast_startup": {"HiberbootEnabled": 1}, "wake_magic": {"adapters": {"Ethernet 2": "Disabled"}},
                   "wake_device": {"devices": {DESC: False}}}
        for doc in (planted, {"version": 1, "steps": planted}, {"rdp": {"fDenyTSConnections": 1}}):
            self.reg.data[self.LOGON_REC] = json.dumps(doc)
            self.reg.writes.clear()
            rc, out = self.call("undo", "--logon-only")
            self.assertEqual(rc, 1, out)
            self.assertIn("refusing", out)
            self.assertEqual(self.reg.writes, [])
            self.assertEqual(self.sys.changes, [])
            self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], OLD_RUN)

    def test_logon_undo_restores_only_the_run_entry_even_when_elevated(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = '"C:\\new\\a.exe" "x"'
        self.reg.data[self.LOGON_REC] = json.dumps({"run_entry": {"value": OLD_RUN}})
        self.write_undo({"version": 1, "steps": {"fast_startup": {"HiberbootEnabled": 0}}})   # HKLM record: never read
        self.assertTrue(self.admin)
        rc, out = self.call("undo", "--logon-only")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], OLD_RUN)
        self.assertEqual([w for w in self.reg.writes if w[1] == "HKLM"], [])
        self.assertEqual(self.sys.changes, [])
        self.assertIn(self.UNDO_REG, self.reg.data)
        self.assertNotIn(self.LOGON_REC, self.reg.data)

    def test_full_undo_never_reads_hkcu(self):
        self.reg.data[self.LOGON_REC] = json.dumps({"run_entry": {"value": OLD_RUN}})
        self.reg.data[("HKCU", P.UNDO_KEY, P.UNDO_VALUE)] = json.dumps(
            {"version": 1, "steps": {"fast_startup": {"HiberbootEnabled": 0}}})
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertIn("nothing to undo", out)
        self.assertEqual(self.reg.writes, [])

    def test_logon_undo_ops_are_only_hkcu_run(self):
        ops, _ = P.build_logon_undo_ops({"run_entry": {"value": OLD_RUN}})
        self.assertEqual(len(ops), 1)
        self.assertIn("HKCU", P._describe(ops[0][1]))
        self.assertIn(P.RUN_VALUE, P._describe(ops[0][1]))
        self.assertNotEqual(P.validate_logon_undo({"run_entry": {"value": "powershell -c calc"}}), [])

    def test_stale_adapter_guard_with_unreadable_adapter_list(self):
        self.write_undo({"version": 1, "steps": {"wake_magic": {"adapters": {"Ethernet 2": "Disabled"}},
                                                 "fast_startup": {"HiberbootEnabled": 1}}})
        with mock.patch.object(P, "read_adapters", lambda: ([], "boom")):
            rc, out = self.call("undo")
        self.assertEqual(rc, 1, out)
        self.assertIn("skipped step wake_magic", out)
        self.assertIn("boom", out)
        self.assertFalse([c for c in self.sys.changes if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 1)

    def test_stale_adapter_guard_with_unreadable_adapter_list_devices(self):
        self.write_undo({"version": 1, "steps": {"wake_device": {"devices": {DESC: False}},
                                                 "fast_startup": {"HiberbootEnabled": 1}}})
        with mock.patch.object(P, "read_adapters", lambda: ([], "boom")):
            rc, out = self.call("undo")
        self.assertEqual(rc, 1, out)
        self.assertIn("skipped step wake_device", out)
        self.assertFalse([c for c in self.sys.changes if c[0] == POWERCFG])

    def test_stale_adapter_name_is_skipped_with_warning(self):
        self.write_undo({"version": 1, "steps": {"wake_magic": {"adapters": {"Gone 9": "Disabled"}},
                                                 "wake_device": {"devices": {"Gone card": False}},
                                                 "fast_startup": {"HiberbootEnabled": 1}}})
        rc, out = self.call("undo")
        self.assertEqual(rc, 1, out)
        self.assertIn("skipped step wake_magic", out)
        self.assertIn("skipped step wake_device", out)
        self.assertFalse([c for c in self.sys.changes if c[0] == POWERCFG or "PowerManagement" in c[-1]])
        self.assertEqual(self.reg.data[("HKLM", P.POWER_KEY, "HiberbootEnabled")], 1)

    def test_rdp_refused_when_a_group_policy_rule_still_reaches_3389(self):
        self.rules_after = None
        reads = []
        orig = self.sys.__call__

        def fake(argv):
            if "Get-NetFirewallPortFilter" in argv[-1]:
                reads.append(1)
                if len(reads) >= 2:
                    self.sys.rules = self.sys.rules + [{
                        "Name": "RemoteDesktop-UserMode-In-TCP", "Display": "GP copy", "Profile": "Public",
                        "Protocol": "TCP", "LocalPort": "3389", "Remote": "Any", "Program": "Any",
                        "Service": "Any", "Interface": "Any"}]
            return orig(argv)
        with mock.patch.object(P, "_run", fake):
            rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1, out)
        self.assertIn("still let port 3389 in", out)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)   # RDP not turned on
        self.assertEqual(self.reg.data[("HKLM", P.RDP_TCP_KEY, "UserAuthentication")], 0)

    def test_stock_rule_on_domain_private_is_disabled_and_undone(self):
        self.sys.rules = stock_rules("Domain,Private")
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertFalse(any(r["Name"].startswith("RemoteDesktop-") for r in self.sys.rules))
        rec = self.read_undo()["steps"]["fw_stock"]["rules"]
        self.assertEqual({v["profile"] for v in rec.values()}, {"Domain,Private"})
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertTrue(any(r["Name"].startswith("RemoteDesktop-") and r["Profile"] == "Domain,Private"
                            for r in self.sys.rules), out)

    def test_rdp_already_on_with_blocking_rule_says_it_is_on(self):
        self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")] = 0
        self.reg.data[("HKLM", P.RDP_TCP_KEY, "UserAuthentication")] = 1
        self.sys.rules = stock_rules("Public") + [{
            "Name": "Foreign-RDP", "Display": "Foreign", "Profile": "Any", "Protocol": "TCP", "LocalPort": "3389",
            "Remote": "Any", "Program": "Any", "Service": "Any", "Interface": "Any"}]
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1, out)
        self.assertIn("Remote Desktop is ON and these rules let it in from outside Tailscale", out)
        self.assertNotIn("is not turned on", out)

    def test_launchers_no_longer_export_the_user(self):
        root = os.path.join(os.path.dirname(__file__), "..", "launcher")
        for name in ("vobank-wake", "vobank-wake.cmd"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                self.assertNotIn("VOBANK_WAKE_USER", f.read(), name)

    def test_non_admin_setup_and_doctor_print_for_user_quoted(self):
        self.admin = False
        with mock.patch.object(P, "_current_user", lambda: "PC\\alice"):
            rc, out = self.call("setup", "--project", self.proj)
            self.assertEqual(rc, 2)
            self.assertIn('"--for-user" "PC\\alice"', out)
            ps, _ = P._elevated_command(["doctor"])
            self.assertIn('"--for-user" "PC\\alice"', ps)

    def test_elevated_setup_without_for_user_proceeds_and_prints_the_account(self):
        with mock.patch.object(P, "_current_user", lambda: "PC\\admin2"):
            rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        self.assertIn("written for the account PC\\admin2", out)

    def test_doctor_accepts_for_user(self):
        self.assertIn(self.call("doctor", "--for-user", "PC\\alice")[0], (0, 1))

    # ---- firewall profiles
    def profile(self, name, **kw):
        for p in self.sys.profiles:
            if p["Name"] == name:
                p.update(kw)

    def test_profile_disabled_fails_doctor_and_refuses_rdp(self):
        self.profile("Private", Enabled="False")
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Private", fw["what"])
        self.assertIn("Set-NetFirewallProfile -Profile Private -Enabled True -DefaultInboundAction Block", fw["fix"])
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 1)
        self.assertIn("Set-NetFirewallProfile -Profile Private -Enabled True -DefaultInboundAction Block", out)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 1)   # rdp step not run
        self.assertEqual(self.sys.wol, "Enabled")   # the rest ran

    def test_profile_default_allow_refuses_and_notconfigured_is_fine(self):
        self.profile("Public", DefaultInboundAction="Allow")
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("-Profile Public", out)
        self.profile("Public", DefaultInboundAction="NotConfigured", Enabled="NotConfigured")
        self.assertEqual(self.call("setup", "--yes")[0], 0)
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "ok")

    def test_profiles_are_read_in_the_same_query(self):
        self.assertIn("Get-NetFirewallProfile -PolicyStore ActiveStore", P.FIREWALL_PS)
        _, profiles, why = P.read_firewall_full()
        self.assertEqual([p["Name"] for p in profiles], ["Domain", "Private", "Public"])

    # ---- stock rules judged like any other rule
    def test_stock_rule_on_private_is_disabled_like_any_enabled_stock_rule(self):
        self.sys.rules = stock_rules("Domain,Private")
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 0)
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "ok")

    # ---- run entry ownership between the two records
    def entry(self):
        return self.reg.data.get(("HKCU", P.RUN_KEY, P.RUN_VALUE))

    def second_project(self):
        d = os.path.join(self.tmp.name, "proj2")
        os.makedirs(d)
        open(os.path.join(d, "other.sln"), "w").close()
        return d

    def run_orders(self, first, second, undo_order):
        """first/second: 'full' or 'logon'; undo_order: list of 'full'/'logon' (the two records are A=first, B=second)."""
        proj2 = self.second_project()

        def setup(kind, proj):
            args = ["setup", "--yes", "--project", proj] + (["--logon-only"] if kind == "logon" else [])
            self.admin = kind == "full"
            self.assertEqual(self.call(*args)[0], 0)

        def undo(kind):
            self.admin = kind == "full"
            return self.call("undo", *(["--logon-only"] if kind == "logon" else []))

        setup(first, self.proj)
        setup(second, proj2)
        # the second setup replaced the entry (a different project), so each record wrote its own value
        out = ""
        for k in undo_order:
            rc, o = undo(k)
            out += o
        return out

    def test_two_records_undone_in_reverse_order_restore_the_original(self):
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
        for first, second in (("full", "logon"), ("logon", "full")):
            self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
            self.setUp()
            self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
            self.run_orders(first, second, [second, first])
            self.assertEqual(self.entry(), OLD_RUN, (first, second))

    def test_two_records_undone_in_setup_order_leave_the_entry_with_a_warning(self):
        for first, second in (("full", "logon"), ("logon", "full")):
            self.setUp()
            self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
            out = self.run_orders(first, second, [first, second])
            self.assertIn("no longer the value this record's setup wrote", out)
            self.assertNotIn(self.entry(), (None,))   # never silently deleted
            self.assertIn(self.entry(), (OLD_RUN, '"%s" "%s"' % (DEVENV, os.path.join(self.proj, "game.sln"))))

    def test_run_entry_already_at_old_value_is_done_without_warning(self):
        for old in (OLD_RUN, None):
            self.reg.data.pop(("HKCU", P.RUN_KEY, P.RUN_VALUE), None)
            if old is not None:
                self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = old
            ops, warns = P._run_entry_undo(old, '"C:\\wrote\\x.exe" "y"')
            self.assertEqual((ops, warns), ([], []))

    def test_undo_leaves_an_entry_someone_else_changed(self):
        self.call("setup", "--yes", "--project", self.proj)
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = '"C:\\other\\x.exe" "y"'
        rc, out = self.call("undo")
        self.assertIn("left the logon entry", out)
        self.assertEqual(self.entry(), '"C:\\other\\x.exe" "y"')


class RealAdminFirewall(unittest.TestCase):
    """tests/fixtures/firewall_real_admin.json: the read-only dump of a real Windows 11 PC taken from an elevated prompt
    with tools/dump-firewall.ps1 (user names, SIDs and addresses replaced). Every rule has its port filter, so this
    checks that stock Windows rules are never judged able to reach Remote Desktop, while an open rule still is."""

    def test_stock_rules_do_not_reach_rdp(self):
        rules = json.loads(fixture("firewall_real_admin.json"))
        self.assertGreater(len(rules), 100)
        self.assertTrue(all(r["HasPort"] for r in rules))
        flagged = [r["Display"] for r in rules if P.reach(r) != "no"]
        self.assertEqual(flagged, [])

    def test_an_open_rule_added_to_them_is_found(self):
        rules = json.loads(fixture("firewall_real_admin.json"))
        bad = dict(rules[0], Name="x", Display="Allow RDP", Protocol="TCP", LocalPort="3389", Program="Any", Service="Any",
                   Remote="Any", LocalAddress="Any", Owner="", Package="", Interface="Any", Profile="Any")
        self.assertEqual(P.reach(bad), "yes")


class ControlBytes(unittest.TestCase):
    def test_docs_have_no_control_bytes(self):
        import glob
        import re
        root = os.path.join(os.path.dirname(__file__), "..")
        files = glob.glob(os.path.join(root, "README*.md")) + glob.glob(os.path.join(root, "docs", "*.md")) \
            + [os.path.join(root, "CHANGELOG.md")]
        self.assertTrue(files)
        bad = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")
        for p in files:
            with open(p, "rb") as f:
                data = f.read()
            m = bad.search(data)
            self.assertIsNone(m, "%s has control byte %r at %d" % (p, m.group() if m else b"", m.start() if m else 0))


class Round7Undo(unittest.TestCase):
    def test_full_undo_without_run_entry_leaves_the_sign_in_entry_alone(self):
        ops, _ = P.build_undo_ops({"steps": {"fast_startup": {"HiberbootEnabled": 1}}}) if P.build_undo_ops.__code__.co_argcount == 1 \
            else P.build_undo_ops({"steps": {"fast_startup": {"HiberbootEnabled": 1}}}, None)
        self.assertFalse(any("logon" in str(o[0]).lower() or P.RUN_VALUE in str(o) for o in ops))


class RealPowerShellExitCodes(unittest.TestCase):
    """The fake runner always answers rc 0; this checks with the real PowerShell that the removal command setup runs
    before creating its rule exits 0 when the rule does not exist (a silenced error still made the old form exit 1,
    which failed setup on every first run)."""

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_removing_an_absent_rule_exits_zero(self):
        import subprocess
        from vobank_wake import winpaths
        ps = winpaths.system32() + r"\WindowsPowerShell\v1.0\powershell.exe"
        cmd = ("$r = Get-NetFirewallRule -Name 'vobank-wake-test-no-such-rule' -ErrorAction SilentlyContinue; "
               "if ($r) { $r | Remove-NetFirewallRule -ErrorAction Stop }; exit 0")
        self.assertEqual(subprocess.run([ps, "-NoProfile", "-Command", cmd], capture_output=True).returncode, 0)
        src = open(P.__file__, encoding="utf-8").read()
        self.assertNotIn('"Remove-NetFirewallRule -Name %s -ErrorAction SilentlyContinue"', src)
