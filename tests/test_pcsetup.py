"""Tests for vobank_wake.pcsetup with a fake runner and fake registry (never touches the real PC)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from vobank_wake import pcsetup as P

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
DESC = "Intel(R) Ethernet Controller (3) I225-V #2"
DEVENV = r"C:\VS\devenv.exe"


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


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

    def __init__(self, adapters=None, armed=None, wol="Disabled", rules=None, tailscale=True):
        self.adapters = adapters if adapters is not None else fixture("adapters.json")
        self.armed = fixture("wake_armed.txt").splitlines() if armed is None else armed
        self.wol = wol
        self.rules = json.loads(fixture("firewall.json")) if rules is None else rules
        self.tailscale = tailscale
        self.calls = []
        self.changes = []  # argv of every changing command

    def __call__(self, argv):
        self.calls.append(argv)
        if argv[0] == "powercfg":
            if argv[1] == "/devicequery":
                return 0, "\n".join(self.armed) + "\n", ""
            if argv[1] == "/deviceenablewake":
                self.changes.append(argv)
                self.armed.append(argv[2])
            elif argv[1] == "/devicedisablewake":
                self.changes.append(argv)
                self.armed = [a for a in self.armed if a != argv[2]]
            return 0, "", ""
        if argv[0].endswith("vswhere.exe"):
            return 0, DEVENV + "\n", ""
        if argv[0].endswith("tailscale") or argv[0].endswith("tailscale.exe"):
            if not self.tailscale:
                return 127, "", "not found"
            if argv[1] == "ip":
                return 0, "100.101.102.103\n", ""
            return 0, json.dumps({"Self": {"DNSName": "mypc.tail1234.ts.net."}}), ""
        script = argv[-1]
        if "Get-NetAdapter -Physical" in script:
            return 0, self.adapters, ""
        if "Get-NetIPAddress" in script:
            return 0, '"192.168.0.17"', ""
        if "Get-NetAdapterPowerManagement" in script and script.startswith("[Console]"):
            return 0, json.dumps({"WakeOnMagicPacket": self.wol, "WakeOnPattern": "Enabled",
                                  "AllowComputerToTurnOffDevice": "Enabled"}), ""
        if "Get-NetFirewallPortFilter" in script:
            return 0, json.dumps(self.rules), ""
        # changes
        self.changes.append(argv)
        if script.startswith("Set-NetAdapterPowerManagement"):
            self.wol = script.rsplit(" ", 1)[1]
        elif script.startswith("New-NetFirewallRule"):
            self.rules.append({"Name": P.RULE_NAME, "Display": P.RULE_DISPLAY, "Profile": "Any",
                               "Remote": P.TAILSCALE_RANGE})
        elif script.startswith("Remove-NetFirewallRule"):
            self.rules = [r for r in self.rules if r["Name"] != P.RULE_NAME]
        elif script.startswith("Set-NetFirewallRule"):
            name = script.split("'")[1]
            for r in self.rules:
                if r["Name"] == name:
                    if "-Enabled False" in script:
                        r["Name"] = "disabled-" + name
                    elif "-Profile" in script:
                        r["Profile"] = script.split("-Profile ")[1].split(" ")[0]
        return 0, "", ""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sys = FakeSystem()
        self.reg = FakeReg({
            ("HKLM", P.POWER_KEY, "HiberbootEnabled"): 1,
            ("HKLM", P.TS_KEY, "fDenyTSConnections"): 1,
            ("HKLM", P.RDP_TCP_KEY, "UserAuthentication"): 0,
        })
        self.admin = True
        for p in (mock.patch.object(P, "_run", lambda a: self.sys(a)),
                  mock.patch.object(P, "REG", self.reg),
                  mock.patch.object(P, "_is_admin", lambda: self.admin),
                  mock.patch.object(P, "_is_windows", lambda: True),
                  mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})):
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

    def read_undo_text(self):
        with open(self.undo_file(), encoding="utf-8") as f:
            return f.read()

    def read_undo(self):
        return json.loads(self.read_undo_text())

    def undo_file(self):
        return os.path.join(self.tmp.name, "vobank-wake", "undo.json")


class SetupTests(Base):
    def test_argv_per_step(self):
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        ps = lambda s: ["powershell", "-NoProfile", "-Command", s]
        ch = self.sys.changes
        self.assertIn(ps("Set-NetAdapterPowerManagement -Name 'Ethernet 2' -WakeOnMagicPacket Enabled"), ch)
        self.assertIn(ps("New-NetFirewallRule -Name 'vobank-wake-rdp-tailscale' -DisplayName "
                         "'vobank-wake RDP via Tailscale' -Direction Inbound -Action Allow -Protocol TCP "
                         "-LocalPort 3389 -RemoteAddress 100.64.0.0/10 -Profile Any"), ch)
        self.assertIn(ps("Set-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -Profile Domain,Private"), ch)
        k = ("HKLM", P.POWER_KEY, "HiberbootEnabled")
        self.assertEqual(self.reg.data[k], 0)
        self.assertEqual(self.reg.data[("HKLM", P.TS_KEY, "fDenyTSConnections")], 0)
        self.assertEqual(self.reg.data[("HKLM", P.RDP_TCP_KEY, "UserAuthentication")], 1)
        sln = os.path.join(self.proj, "game.sln")
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], '"%s" "%s"' % (DEVENV, sln))

    def test_device_wake_argv_when_not_armed(self):
        self.sys.armed = ["HID Keyboard Device (004)"]
        self.call("setup", "--yes")
        self.assertIn(["powercfg", "/deviceenablewake", DESC], self.sys.changes)

    def test_folder_when_zero_or_two_solutions(self):
        open(os.path.join(self.proj, "b.sln"), "w").close()
        self.assertEqual(P.solution_target(self.proj), self.proj)
        os.remove(os.path.join(self.proj, "b.sln"))
        os.remove(os.path.join(self.proj, "game.sln"))
        self.assertEqual(P.solution_target(self.proj), self.proj)

    def test_vscode_entry(self):
        with mock.patch.object(P, "find_code", lambda: r"C:\vs\Code.exe"):
            self.call("setup", "--yes", "--editor", "code", "--project", self.proj)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], '"C:\\vs\\Code.exe" "%s"' % self.proj)

    def test_undo_json_written_before_first_change(self):
        seen = []
        orig = self.sys.__call__

        def spy(argv):
            if argv[-1].startswith(("Set-", "New-", "Remove-")) or argv[1].startswith("/deviceenable"):
                seen.append(os.path.exists(self.undo_file()))
            return orig(argv)
        orig_set = self.reg.set

        def spy_set(*a):
            seen.append(os.path.exists(self.undo_file()))
            orig_set(*a)
        self.reg.set = spy_set
        with mock.patch.object(P, "_run", spy):
            self.call("setup", "--yes", "--project", self.proj)
        self.assertTrue(seen and all(seen))
        doc = self.read_undo()
        self.assertEqual(doc["steps"]["fast_startup"]["HiberbootEnabled"], 1)
        self.assertEqual(doc["steps"]["wake_magic"], {"adapter": "Ethernet 2", "value": "Disabled"})
        self.assertEqual(doc["steps"]["rdp"], {"fDenyTSConnections": 1, "UserAuthentication": 0})
        self.assertEqual(doc["steps"]["fw_stock"]["rules"][0]["profile"], "Any")
        self.assertFalse(os.path.exists(self.undo_file() + ".tmp"))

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
        self.assertFalse(os.path.exists(self.undo_file()))

    def test_non_admin_refused(self):
        self.admin = False
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 2)
        self.assertIn("Start-Process -Verb RunAs", out)
        self.assertIn("vobank_wake setup --yes", out)
        self.assertEqual(self.sys.changes, [])
        self.assertFalse(os.path.exists(self.undo_file()))

    def test_confirmation_declined(self):
        with mock.patch("builtins.input", return_value="n"):
            rc, out = self.call("setup")
        self.assertEqual(rc, 1)
        self.assertEqual(self.sys.changes, [])
        self.assertFalse(os.path.exists(self.undo_file()))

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
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = "old-value"
        self.sys.armed = ["HID Keyboard Device (004)"]
        orig_reg = dict(self.reg.data)
        orig_rules = json.loads(json.dumps(self.sys.rules))
        self.call("setup", "--yes", "--project", self.proj)
        self.assertNotEqual(self.reg.data, orig_reg)
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.reg.data, orig_reg)
        self.assertEqual(self.sys.wol, "Disabled")
        self.assertNotIn(DESC, self.sys.armed)
        self.assertEqual(self.sys.rules, orig_rules)
        self.assertFalse(os.path.exists(self.undo_file()))
        done = [f for f in os.listdir(os.path.dirname(self.undo_file())) if f.startswith("undo.json.done-")]
        self.assertEqual(len(done), 1)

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
        self.assertIn("vobank_wake undo", out)
        rc, out = self.call("undo", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.sys.changes), n)
        self.assertTrue(os.path.exists(self.undo_file()))

    def test_nothing_to_undo(self):
        rc, out = self.call("undo")
        self.assertEqual(rc, 0)
        self.assertIn("nothing to undo", out)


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
        # only the informational "also allowed on the home LAN" warning remains (stock rule, Private/Domain)
        self.assertEqual([(c["id"], c["status"]) for c in bad], [("firewall", "warn")])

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


class HelperTests(unittest.TestCase):
    def test_tailscale_only(self):
        self.assertTrue(P.is_tailscale_only("100.64.0.0/10"))
        self.assertFalse(P.is_tailscale_only("Any"))
        self.assertFalse(P.is_tailscale_only(""))

    def test_quote(self):
        self.assertEqual(P._q("a'b"), "'a''b'")


if __name__ == "__main__":
    unittest.main()
