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
OLD_RUN = '"C:\\old\\app.exe" "C:\\old\\proj"'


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

    def __init__(self, adapters=None, armed=None, wol="Disabled", rules=None, tailscale=True, ts_adapter=True):
        self.adapters = adapters if adapters is not None else fixture("adapters.json")
        self.armed = fixture("wake_armed.txt").splitlines() if armed is None else armed
        self.wol = wol
        self.rules = json.loads(fixture("firewall.json")) if rules is None else rules
        self.tailscale = tailscale
        self.ts_adapter = ts_adapter
        self.icacls_rc = 0
        self.icacls = []
        self.calls = []
        self.changes = []  # argv of every changing command

    def __call__(self, argv):
        self.calls.append(argv)
        if argv[0] == "icacls":
            self.icacls.append(argv)
            return self.icacls_rc, "", "denied" if self.icacls_rc else ""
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
            return 0, json.dumps(self.rules), ""
        # changes
        self.changes.append(argv)
        if script.startswith("Set-NetAdapterPowerManagement"):
            self.wol = script.rsplit(" ", 1)[1]
        elif script.startswith("New-NetFirewallRule"):
            self.rules.append({"Name": P.RULE_NAME, "Display": P.RULE_DISPLAY, "Profile": "Any",
                               "Protocol": "TCP", "LocalPort": "3389", "Remote": P.TAILSCALE_RANGE,
                               "Program": "Any", "Service": "Any",
                               "Interface": "Tailscale" if "-InterfaceAlias 'Tailscale'" in script else "Any"})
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
                  mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name,
                                               "ProgramData": os.path.join(self.tmp.name, "pd")})):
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
        return os.path.join(self.tmp.name, "pd", "vobank-wake", "undo.json")


class SetupTests(Base):
    def test_argv_per_step(self):
        rc, out = self.call("setup", "--yes", "--project", self.proj)
        self.assertEqual(rc, 0, out)
        ps = lambda s: ["powershell", "-NoProfile", "-Command", s]
        ch = self.sys.changes
        self.assertIn(ps("Set-NetAdapterPowerManagement -Name 'Ethernet 2' -WakeOnMagicPacket Enabled"), ch)
        self.assertIn(ps("New-NetFirewallRule -Name 'vobank-wake-rdp-tailscale' -DisplayName "
                         "'vobank-wake RDP via Tailscale' -Direction Inbound -Action Allow -Protocol TCP "
                         "-LocalPort 3389 -RemoteAddress 100.64.0.0/10 -InterfaceAlias 'Tailscale' -Profile Any"), ch)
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
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = OLD_RUN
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

    def test_setup_trims_public_on_tcp_and_udp_stock_rules(self):
        self.call("setup", "--yes")
        names = {r["Name"]: r["Profile"] for r in self.sys.rules}
        self.assertEqual(names["RemoteDesktop-UserMode-In-TCP"], "Domain,Private")
        self.assertEqual(names["RemoteDesktop-UserMode-In-UDP"], "Domain,Private")
        self.assertEqual(len(self.read_undo()["steps"]["fw_stock"]["rules"]), 2)

    def test_doctor_flags_foreign_range_rule_on_public(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Dev ports", Protocol="UDP", LocalPort="3000-4000",
                                        Profile="Public"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "FAIL")
        self.assertIn("Dev ports", fw["what"])

    def test_doctor_flags_foreign_lan_rule_as_warning(self):
        self.call("setup", "--yes")
        self.sys.rules.append(self.rule(Name="Foreign", Display="Lan thing", Profile="Private", LocalPort="Any",
                                        Protocol="Any"))
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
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
        self.assertFalse(os.path.exists(self.undo_file()))

    def test_doctor_without_admin_says_not_checked_with_command(self):
        self.admin = False
        fw = [c for c in P.run_doctor()["checks"] if c["id"] == "firewall"][0]
        self.assertEqual(fw["status"], "warn")
        self.assertIn("not checked (needs an administrator prompt)", fw["what"])
        self.assertIn("Start-Process -Verb RunAs", fw["fix"])
        self.assertIn("vobank_wake doctor", fw["fix"])
        self.assertFalse([c for c in self.sys.calls if "Get-NetFirewallPortFilter" in c[-1]])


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

    def write_undo(self, doc):
        os.makedirs(os.path.dirname(self.undo_file()), exist_ok=True)
        with open(self.undo_file(), "w", encoding="utf-8") as f:
            json.dump(doc, f)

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
        self.assertTrue(os.path.exists(self.undo_file()))

    def test_refuses_tampered_values(self):
        self.refuses(self.good(wake_magic={"adapter": "Ethernet 2", "value": "Enabled; calc"}), "unexpected value")
        self.refuses(self.good(wake_magic={"adapter": "Nope 9", "value": "Disabled"}), "does not exist")
        self.refuses(self.good(wake_magic={"adapter": self.PAYLOAD, "value": "Disabled"}), "does not exist")
        self.refuses(self.good(wake_device={"device": "Evil", "armed": False}), "not a network adapter")
        self.refuses(self.good(wake_device={"device": DESC, "armed": "yes"}), "true or false")
        self.refuses(self.good(fast_startup={"HiberbootEnabled": 7}), "0 or 1")
        self.refuses(self.good(fast_startup={"HiberbootEnabled": True}), "0 or 1")
        self.refuses(self.good(rdp={"fDenyTSConnections": 0, "UserAuthentication": "1"}), "UserAuthentication")
        self.refuses(self.good(fw_stock={"rules": [{"name": "x'; calc; '", "profile": "Any", "enabled": True}]}),
                     "bad rule entry")
        self.refuses(self.good(fw_stock={"rules": [{"name": "RemoteDesktop-UserMode-In-TCP", "profile": "Any;calc",
                                                    "enabled": True}]}), "bad rule entry")
        self.refuses(self.good(fw_stock={"rules": [{"name": "RemoteDesktop-UserMode-In-TCP", "profile": "Any",
                                                    "enabled": 1}]}), "bad rule entry")
        self.refuses(self.good(run_entry={"value": "powershell -c calc"}), "logon entry")
        self.refuses(self.good(mystery={}), "unknown step")
        self.refuses({"version": 2, "steps": {}}, "version 1")

    def test_valid_profiles_accepted(self):
        for prof in ("Any", "Domain,Private", "Public", "Domain,Private,Public"):
            doc = self.good(fw_stock={"rules": [{"name": "RemoteDesktop-UserMode-In-UDP", "profile": prof,
                                                 "enabled": True}]})
            self.assertEqual(P.validate_undo(doc, None), [], prof)

    def test_undo_json_goes_to_programdata_with_admin_only_acl_first(self):
        order = []
        orig = P._atomic_write

        def spy_write(path, data):
            order.append(("write", len(self.sys.icacls)))
            orig(path, data)
        with mock.patch.object(P, "_atomic_write", spy_write):
            self.call("setup", "--yes")
        self.assertEqual(order, [("write", 4)])   # all four icacls calls happened before the write
        self.assertTrue(os.path.exists(self.undo_file()))
        flat = [" ".join(a) for a in self.sys.icacls]
        self.assertTrue(all(a.startswith("icacls " + os.path.join(self.tmp.name, "pd", "vobank-wake")) for a in flat))
        self.assertIn("/setowner *S-1-5-32-544", flat[0])
        self.assertIn("/reset", flat[1])
        self.assertIn("/inheritance:r", flat[2])
        self.assertIn("*S-1-5-32-544:(OI)(CI)F", flat[3])
        self.assertIn("*S-1-5-18:(OI)(CI)F", flat[3])
        self.assertNotIn("Users:(OI)(CI)F", flat[3])
        self.assertFalse(any("(W)" in f or ":(OI)(CI)M" in f for f in flat))

    def test_setup_stops_when_acl_cannot_be_set(self):
        self.sys.icacls_rc = 5
        rc, out = self.call("setup", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("nothing was changed", out)
        self.assertEqual(self.sys.changes, [])
        self.assertEqual(self.reg.writes, [])
        self.assertFalse(os.path.exists(self.undo_file()))

    def test_real_undo_ignores_the_per_user_copy_but_dry_run_reads_it(self):
        legacy = os.path.join(self.tmp.name, "vobank-wake", "undo.json")
        os.makedirs(os.path.dirname(legacy))
        with open(legacy, "w", encoding="utf-8") as f:
            json.dump(self.good(fast_startup={"HiberbootEnabled": 1}), f)
        rc, out = self.call("undo")
        self.assertIn("nothing to undo", out)
        self.assertEqual(self.reg.writes, [])
        rc, out = self.call("undo", "--dry-run")
        self.assertIn("per-user copy", out)
        self.assertIn("restore fast startup", out)

    def test_planted_invalid_previous_record_is_not_merged(self):
        self.write_undo(self.good(run_entry={"value": "powershell -c calc"}))
        self.call("setup", "--yes")
        self.assertNotIn("calc", self.read_undo_text())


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
        self.assertEqual([w[3] for w in self.reg.writes], ["UserAuthentication"])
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
        self.assertEqual(self.read_undo()["steps"]["wake_magic"]["value"], P.UNKNOWN)

    def test_unreadable_wake_armed_list_is_not_changed(self):
        def failing(argv):
            if argv[0] == "powercfg" and argv[1] == "/devicequery":
                return 1, "", "powercfg failed"
            return self.sys(argv)
        with mock.patch.object(P, "_run", failing):
            self.call("setup", "--yes")
        self.assertFalse([c for c in self.sys.changes if c[0] == "powercfg"])
        self.assertEqual(self.read_undo()["steps"]["wake_device"]["armed"], P.UNKNOWN)

    def test_undo_skips_unknown_and_unsupported_with_warning(self):
        doc = {"version": 1, "steps": {
            "wake_magic": {"adapter": "Ethernet 2", "value": "Unsupported"},
            "wake_device": {"device": DESC, "armed": P.UNKNOWN},
            "fast_startup": {"HiberbootEnabled": P.UNKNOWN},
            "rdp": {"fDenyTSConnections": P.UNKNOWN, "UserAuthentication": 0},
            "run_entry": {"value": P.UNKNOWN}}}
        os.makedirs(os.path.dirname(self.undo_file()))
        with open(self.undo_file(), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)] = "keep"
        rc, out = self.call("undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.count("warn: skipped"), 5)
        self.assertEqual(self.reg.data[("HKCU", P.RUN_KEY, P.RUN_VALUE)], "keep")
        self.assertEqual([w[3] for w in self.reg.writes], ["UserAuthentication"])
        self.assertFalse([c for c in self.sys.changes if "Set-NetAdapterPowerManagement" in c[-1]])
        self.assertFalse([c for c in self.sys.changes if c[0] == "powercfg"])


class ElevatedAndProject(Base):
    def test_elevated_command_quotes_and_changes_folder(self):
        root = r"C:\Users\O'Brien\my plugins\wake"
        exe = r"C:\Program Files\Python 3\python.exe"
        with mock.patch.object(P, "_package_root", lambda: root), mock.patch.object(P.sys, "executable", exe):
            ps, manual = P._elevated_command(["setup", "--project", r"C:\My 'Proj' \x", "--yes"])
        self.assertTrue(ps.startswith("Start-Process -Verb RunAs -FilePath cmd.exe "))
        self.assertIn("-WorkingDirectory 'C:\\Users\\O''Brien\\my plugins\\wake'", ps)
        arg = ps.split("-ArgumentList ", 1)[1]
        self.assertTrue(arg.startswith("'/k \"") and arg.endswith("\"'"))
        self.assertIn("C:\\My ''Proj'' \\x", arg)
        self.assertIn('"C:\\Program Files\\Python 3\\python.exe" -E -s -m vobank_wake setup --project', arg)
        self.assertIn('cd /d "%s"' % root, manual)
        self.assertIn("Run as administrator", manual)
        self.assertIn("\"C:\\My 'Proj' \\x\"", manual)

    def test_non_admin_setup_prints_absolute_project_in_command(self):
        self.admin = False
        rc, out = self.call("setup", "--project", self.proj)
        self.assertEqual(rc, 2)
        self.assertIn("Start-Process -Verb RunAs", out)
        self.assertIn("-WorkingDirectory", out)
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
