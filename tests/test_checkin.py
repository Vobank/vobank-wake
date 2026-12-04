"""Tests for vobank_wake.checkin: fakes only (no real scheduled task, no network, no real power state)."""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from vobank_wake import checkin as C
from vobank_wake import winpaths

SYS32 = r"C:\Windows\System32"
REAL_GET = C._http_get      # the original, before setUp patches the module attribute


def msg(i, text, t, event="message"):
    return json.dumps({"id": i, "time": t, "event": event, "topic": "x", "message": text})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1_800_000_000
        self.mono = 0.0
        self.sleeps = []
        self.states = []
        self.posts = []
        self.gets = []
        self.body = b""
        self.get_error = None
        self.alive = True
        self.pstart = None
        self.runs = []
        self.run_result = (0, "", "")
        for name, val in [("data_dir", lambda: self.tmp.name), ("_now", lambda: self.now),
                          ("_monotonic", lambda: self.mono), ("_sleep", self.fake_sleep),
                          ("_http_get", self.fake_get), ("_http_post", self.fake_post),
                          ("_set_execution_state", lambda f: self.states.append(f) or 1),
                          ("_run", self.fake_run), ("_awake_clocks", lambda: None),
                          ("_pid_alive", lambda pid: self.alive), ("_proc_start", lambda pid: self.pstart)]:
            p = mock.patch.object(C, name, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(winpaths, "_system_directory", return_value=SYS32)
        p.start()
        self.addCleanup(p.stop)

    def fake_sleep(self, s):
        self.sleeps.append(s)
        self.mono += s

    def fake_get(self, url, timeout=10, cap=0):
        self.gets.append((url, timeout, cap))
        if self.get_error:
            raise C.CheckinError(self.get_error)
        return self.body

    def fake_post(self, url, text, timeout=10):
        self.posts.append((url, text))

    def fake_run(self, argv):
        self.runs.append(argv)
        return self.run_result

    def cfg(self, **kw):
        c = {"topic": "vw-" + "A" * 32, "word": "wake-abcdefgh", "server": "https://ntfy.sh", "every": 10, "stay": 3.0}
        c.update(kw)
        C.save_config(c)
        return c

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = C.main(list(argv))
        return rc, out.getvalue(), err.getvalue()


class TaskXmlTests(Base):
    def xml(self, **kw):
        a = dict(python=r"C:\Python\pythonw.exe", workdir=r"C:\plug in", every=10, stay=3.0, user=r"PC\me",
                 start="2026-12-04T10:00:00")
        a.update(kw)
        return C.build_task_xml(**a)

    def test_content(self):
        x = self.xml()
        self.assertIn("<WakeToRun>true</WakeToRun>", x)
        self.assertIn("<Interval>PT10M</Interval>", x)
        self.assertNotIn("<Duration>", x)
        self.assertIn("<DisallowStartIfOnBatteries>false<", x)
        self.assertIn("<StopIfGoingOnBatteries>false<", x)
        self.assertIn("<StartWhenAvailable>false<", x)
        self.assertIn("<MultipleInstancesPolicy>IgnoreNew<", x)
        self.assertIn("<ExecutionTimeLimit>PT24H0M<", x)         # a fixed day: holds may follow each other
        self.assertIn("<Command>C:\\Python\\pythonw.exe</Command>", x)
        self.assertIn("<Arguments>-E -s -m vobank_wake checkin run</Arguments>", x)
        self.assertIn("<WorkingDirectory>C:\\plug in</WorkingDirectory>", x)
        self.assertIn("<LogonType>InteractiveToken</LogonType>", x)
        self.assertIn("<RunLevel>LeastPrivilege</RunLevel>", x)
        self.assertNotIn("Password", x)
        self.assertNotIn("S4U", x)

    def test_paths_absolute_and_escaped(self):
        x = self.xml(workdir=r"C:\a&b", user=r"D\<x>")
        self.assertIn("C:\\a&amp;b", x)
        self.assertIn("D\\&lt;x&gt;", x)

    def test_interval_follows_option(self):
        self.assertIn("<Interval>PT25M</Interval>", self.xml(every=25))

    def test_xml_is_well_formed(self):
        import xml.dom.minidom
        xml.dom.minidom.parseString(self.xml().split("?>", 1)[1])

    def test_schtasks_argv_absolute(self):
        for argv in (C.schtasks_create_argv(r"C:\x.xml"), C.schtasks_delete_argv(), C.schtasks_query_argv()):
            self.assertTrue(os.path.isabs(argv[0]))
            self.assertEqual(os.path.basename(argv[0]).lower(), "schtasks.exe")
            self.assertEqual(os.path.dirname(argv[0]), SYS32)
        self.assertEqual(C.schtasks_create_argv(r"C:\x.xml")[1:], ["/Create", "/TN", C.TASK_NAME, "/XML", r"C:\x.xml", "/F"])

    def test_enable_writes_xml_and_calls_schtasks(self):
        seen = {}

        def run(argv):
            self.runs.append(argv)
            with open(argv[argv.index("/XML") + 1], encoding="utf-16") as f:
                seen["xml"] = f.read()
            return 0, "", ""
        with mock.patch.object(C, "_run", run), mock.patch.object(C, "python_for_task", return_value=r"C:\Py\python.exe"):
            rc, out, err = self.cli("enable", "--every", "15", "--stay", "2")
        self.assertEqual(rc, 0, err)
        self.assertIn("<Interval>PT15M</Interval>", seen["xml"])
        self.assertIn("<ExecutionTimeLimit>PT24H0M<", seen["xml"])
        self.assertTrue(os.path.isabs(re.search(r"<WorkingDirectory>(.*)</", seen["xml"]).group(1)))
        cfg = C.load_config()
        self.assertTrue(re.fullmatch(r"vw-[A-Za-z0-9_-]{20,}", cfg["topic"]))
        self.assertIn("https://ntfy.sh/%s/publish?message=%s" % (cfg["topic"], cfg["word"]), out)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "checkin-task.xml")))

    def test_enable_rejects_bad_options(self):
        for bad in (["--every", "4"], ["--every", "61"], ["--every", "x"], ["--stay", "99"]):
            with self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.cli("enable", *bad)
        rc, _, err = self.cli("enable", "--server", "http://ntfy.example.org")
        self.assertEqual(rc, 2)
        self.assertEqual(self.runs, [])

    def test_enable_keeps_topic_unless_rotate(self):
        self.cli("enable")
        t1 = C.load_config()["topic"]
        self.cli("enable")
        self.assertEqual(C.load_config()["topic"], t1)
        self.cli("enable", "--rotate")
        self.assertNotEqual(C.load_config()["topic"], t1)

    def test_enable_schtasks_failure(self):
        self.run_result = (1, "", "Access denied")
        rc, _, err = self.cli("enable")
        self.assertEqual(rc, 2)
        self.assertIn("Access denied", err)

    def test_topic_alphabet(self):
        for _ in range(20):
            self.assertRegex(C.new_topic(), r"^vw-[A-Za-z0-9_-]{20,}$")


class PollTests(Base):
    def test_url_first_and_since_last(self):
        c = self.cfg()
        win = 2 * c["every"] + c.get("wake_grace", 15)
        self.assertEqual(C.poll_url(c), "https://ntfy.sh/%s/json?poll=1&since=%dm" % (c["topic"], win))
        c30 = dict(c, every=30)   # a fresh topic with long intervals still sees a press made 20 min before the check
        self.assertIn("since=75m", C.poll_url(c30))
        c["last_id"] = "abc123"
        self.assertTrue(C.poll_url(c).endswith("/json?poll=1&since=abc123"))

    def test_phone_url(self):
        c = self.cfg(server="https://ntfy.example.org")
        self.assertEqual(C.phone_url(c), "https://ntfy.example.org/%s/publish?message=wake-abcdefgh" % c["topic"])

    def test_parse_multiple_and_picks_newest_wake(self):
        body = "\n".join([msg("a", "hello", 10), msg("b", "wake-abcdefgh", 11), msg("c", "other", 12),
                          msg("d", "wake-abcdefgh", 13), msg("e", "x", 5, event="open")]).encode()
        wake, newest = C.parse_messages(body, "wake-abcdefgh")
        self.assertEqual(wake["id"], "d")
        self.assertEqual(newest["id"], "d")

    def test_wrong_word_and_case(self):
        body = "\n".join([msg("a", "WAKE-ABCDEFGH", 10), msg("b", "wake-abcdefgh ", 11), msg("c", "wake", 12)]).encode()
        wake, newest = C.parse_messages(body, "wake-abcdefgh")
        self.assertIsNone(wake)
        self.assertEqual(newest["id"], "c")

    def test_old_and_handled_messages_ignored(self):
        body = "\n".join([msg("a", "wake-abcdefgh", 10), msg("b", "wake-abcdefgh", 20)]).encode()
        self.assertEqual(C.parse_messages(body, "wake-abcdefgh", last_id="b", last_time=20)[0], None)
        self.assertIsNone(C.parse_messages(body[:body.index(b"\n")], "wake-abcdefgh", last_id=None, last_time=11)[0])
        self.assertEqual(C.parse_messages(body, "wake-abcdefgh", last_id="a", last_time=10)[0]["id"], "b")

    def test_malformed_lines(self):
        body = b'not json\n{"id": 1}\n[1,2]\n{"event":"message","id":"a","time":"x","message":"wake-abcdefgh"}\n' \
               b'{"event":"message","id":"a","time":true,"message":"wake-abcdefgh"}\n\xff\xfe\n' \
               + msg("z", "wake-abcdefgh", 50).encode()
        wake, newest = C.parse_messages(body, "wake-abcdefgh")
        self.assertEqual(wake["id"], "z")
        self.assertEqual(C.parse_messages(b"", "w"), (None, None))
        self.assertEqual(C.parse_messages(b"{{{", "w"), (None, None))

    def test_poll_once_records_last_seen(self):
        c = self.cfg()
        self.body = (msg("m1", "hi", self.now - 1) + "\n" + msg("m2", "wake-abcdefgh", self.now)).encode()
        self.assertEqual(C.poll_once(c)["id"], "m2")
        self.assertEqual((c["last_id"], c["last_msg_time"]), ("m2", self.now))
        url, timeout, cap = self.gets[0]
        self.assertEqual((timeout, cap), (10, C.RESPONSE_CAP))
        self.assertTrue(url.startswith("https://"))
        self.assertIsNone(C.poll_once(c))            # the same body again: already handled

    def test_http_get_streams_complete_lines_up_to_cap(self):
        import io as _io

        class R(_io.BytesIO):
            def __enter__(s): return s
            def __exit__(s, *a): return False

        class O:
            def __init__(s, data): s.data = data
            def open(s, req, timeout=None): return R(s.data)
        data = b"aaaa\nbbbb\ncccc\n"
        with mock.patch.object(C.urllib.request, "build_opener", return_value=O(data)):
            r = REAL_GET("https://ntfy.sh/t/json", 10, 100)
            self.assertEqual((bytes(r), r.truncated), (data, False))
            r = REAL_GET("https://ntfy.sh/t/json", 10, 11)
            self.assertEqual((bytes(r), r.truncated), (b"aaaa\nbbbb\n", True))
        with self.assertRaises(C.CheckinError):
            REAL_GET("http://ntfy.sh/t/json")

    def test_truncated_flood_still_advances_since(self):
        c = self.cfg()
        body = C._Body((msg("a", "x", self.now - 2) + "\n" + msg("b", "y", self.now - 1) + "\n").encode())
        body.truncated = True
        self.body = body
        self.assertIsNone(C.poll_once(c))
        self.assertEqual(c["last_id"], "b")
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("truncated", f.read())

    def test_old_wake_ignored_but_marked_seen(self):
        c = self.cfg(every=10)
        self.body = msg("o", "wake-abcdefgh", self.now - 36 * 60).encode()
        self.assertIsNone(C.poll_once(c))
        self.assertEqual(c["last_id"], "o")
        self.body = msg("n", "wake-abcdefgh", self.now - 34 * 60).encode()
        self.assertEqual(C.poll_once(c)["id"], "n")
        c2 = self.cfg(every=10, wake_grace=0)
        self.body = msg("p", "wake-abcdefgh", self.now - 21 * 60).encode()
        self.assertIsNone(C.poll_once(c2))

    def test_fast_pc_clock_still_accepts_fresh_press(self):
        c = self.cfg()
        self.now += 30 * 60                       # the PC clock runs 30 min fast
        body = C._Body(msg("f", "wake-abcdefgh", self.now - 30 * 60).encode())
        body.date = self.now - 30 * 60 + 5        # the server's clock
        self.body = body
        self.assertEqual(C.poll_once(c)["id"], "f")
        self.body = C._Body(msg("g", "wake-abcdefgh", self.now - 30 * 60 - 40 * 60).encode())
        self.body.date = self.now - 30 * 60
        self.assertIsNone(C.poll_once(c))

    def test_http_date_parsed(self):
        self.assertEqual(C._parse_http_date("Thu, 01 Jan 1970 00:01:00 GMT"), 60.0)
        self.assertIsNone(C._parse_http_date("garbage"))
        self.assertIsNone(C._parse_http_date(None))

    def test_baseline_time_ignores_older_messages(self):
        c = self.cfg(baseline_time=self.now - 5)
        self.body = msg("o", "wake-abcdefgh", self.now - 6).encode()
        self.assertIsNone(C.poll_once(c))

    def test_retry_until_network_up(self):
        c = self.cfg()
        results = [C.CheckinError("down"), C.CheckinError("down"), msg("m", "wake-abcdefgh", self.now).encode()]

        def get(url, timeout=10, cap=0):
            r = results.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(C, "_http_get", get):
            self.assertEqual(C.poll_with_retry(c)["id"], "m")
        self.assertEqual(self.sleeps, [5, 5])

    def test_retry_gives_up_within_45s(self):
        self.get_error = "down"
        with self.assertRaises(C.CheckinError):
            C.poll_with_retry(self.cfg())
        self.assertLessEqual(sum(self.sleeps), 45)
        self.assertGreaterEqual(len(self.gets), 5)


class RunTests(Base):
    def test_rotate_during_a_poll_is_not_undone(self):
        c = self.cfg()
        old_topic = c["topic"]
        self.body = b""
        real_get = C._http_get

        def get_and_rotate(*a, **k):
            fresh = dict(C.load_config(), topic="vw-" + "B" * 32, word="wake-zzzzzzzz")   # `enable --rotate` meanwhile
            C.save_config(fresh)
            return real_get(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get_and_rotate):
            C.run_check(c)
        self.assertNotEqual(C.load_config()["topic"], old_topic)

    def test_a_check_cannot_move_the_floor_or_position_back(self):
        c = self.cfg(baseline_time=self.now - 5000)
        self.body = b""
        real_get = C._http_get

        def get_and_test_advances(*a, **k):
            fresh = dict(C.load_config(), baseline_time=int(self.now) + 61, last_id="t9", last_msg_time=int(self.now))
            C.save_config(fresh)                     # `checkin test` moved the floor and position meanwhile
            return real_get(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get_and_test_advances):
            C.run_check(c)
        cur = C.load_config()
        self.assertEqual((cur["baseline_time"], cur["last_id"]), (int(self.now) + 61, "t9"))

    def test_no_hold_when_rotated_during_the_poll(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        real_get = C._http_get

        def get_and_rotate(*a, **k):
            C.save_config(dict(C.load_config(), topic="vw-" + "C" * 32, word="wake-yyyyyyyy"))
            return real_get(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get_and_rotate),                 mock.patch.object(C, "keep_awake", side_effect=AssertionError("must not hold")):
            self.assertEqual(C.run_check(c), "nothing")
        self.assertEqual(self.posts, [])               # no acknowledgement either

    def test_plain_disable_during_a_poll_prevents_the_hold(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        real_get = C._http_get

        def get_and_disable(*a, **k):
            C.save_config(dict(C.load_config(), disabled=True))   # what `checkin disable` writes
            return real_get(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get_and_disable),                 mock.patch.object(C, "keep_awake", side_effect=AssertionError("must not hold")):
            self.assertEqual(C.run_check(c), "nothing")

    def test_save_retries_a_briefly_blocked_rename(self):
        c = self.cfg()
        calls = []
        real = os.replace

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(5, "Access is denied")
            return real(a, b)
        with mock.patch.object(C.os, "replace", side_effect=flaky):
            C.save_config(dict(c, every=15))
        self.assertEqual(C.load_config()["every"], 15)

    def test_a_disk_error_while_saving_ends_the_check_without_a_traceback(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        with mock.patch.object(C.os, "fsync", side_effect=OSError(28, "No space left on device")),                 mock.patch.object(C, "keep_awake", side_effect=AssertionError("must not hold")):
            self.assertEqual(C.run_check(c), "error")
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("could not save", f.read())

    def test_an_incomplete_http_read_is_a_retried_network_error(self):
        import http.client
        with mock.patch.object(C.urllib.request.OpenerDirector, "open", side_effect=http.client.IncompleteRead(b"x")):
            with self.assertRaises(C.CheckinError):      # a network error the retry loop handles, not a crash
                REAL_GET("https://ntfy.sh/x/json?poll=1", 1, 1024)

    def test_checkin_test_waits_for_a_batched_mailbox(self):
        c = self.cfg()
        reads = []
        real = C._http_get

        def get(*a, **k):
            reads.append(1)
            if len(reads) == 1:
                self.body = b""                                   # not written yet on the server
            else:
                self.body = msg("t1", c["word"], int(self.now)).encode()
            return real(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get):
            rc, out, err = self.cli("test")
        self.assertEqual(rc, 0, err)
        self.assertGreaterEqual(len(reads), 2)

    def test_forget_during_a_poll_is_not_undone(self):
        c = self.cfg()
        self.body = b""
        real_get = C._http_get

        def get_and_forget(*a, **k):
            os.remove(C.config_path())
            return real_get(*a, **k)
        with mock.patch.object(C, "_http_get", side_effect=get_and_forget):
            C.run_check(c)
        self.assertFalse(os.path.exists(C.config_path()))

    def test_a_press_made_during_a_hold_does_not_wake_again_after_it(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        with mock.patch.object(C, "keep_awake", return_value="slept"):
            self.assertEqual(C.run_check(c), "woke")            # first press: woke, then the user slept the PC
        hold_end = self.now
        c = C.load_config()
        self.assertGreaterEqual(c["baseline_time"], hold_end - 1)
        self.now += 600                                           # the next scheduled check
        self.body = msg("p2", c["word"], hold_end - 120).encode()   # pressed again while the PC was already awake
        self.assertEqual(C.run_check(c), "nothing")

    def test_nothing_exits_quickly_without_keep_awake(self):
        c = self.cfg()
        self.body = msg("a", "hi", self.now).encode()
        self.assertEqual(C.run_check(c), "nothing")
        self.assertEqual(self.states, [])
        self.assertEqual(self.sleeps, [])
        saved = C.load_config()
        self.assertEqual(saved["last_id"], "a")
        self.assertEqual(saved["last_check"], self.now)
        self.assertNotIn("last_wake", saved)

    def test_wake_holds_with_right_flags_then_releases(self):
        c = self.cfg(stay=1.0)
        self.body = msg("w1", "wake-abcdefgh", self.now).encode()
        self.assertEqual(C.run_check(c), "woke")
        self.assertEqual(self.states, [C.ES_CONTINUOUS | C.ES_SYSTEM_REQUIRED, C.ES_CONTINUOUS])
        self.assertEqual(C.ES_CONTINUOUS | C.ES_SYSTEM_REQUIRED, 0x80000001)
        self.assertAlmostEqual(sum(self.sleeps), 3600)
        self.assertEqual(C.load_config()["last_wake"], self.now)
        self.assertEqual(self.posts, [("https://ntfy.sh/%s" % c["topic"], "PC is awake")])
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("wake word received", f.read())

    def test_state_released_when_interrupted(self):
        self.body = msg("w1", "wake-abcdefgh", self.now).encode()

        def boom(s):
            raise KeyboardInterrupt
        with mock.patch.object(C, "_sleep", boom), self.assertRaises(KeyboardInterrupt):
            C.run_check(self.cfg())
        self.assertEqual(self.states[-1], C.ES_CONTINUOUS)

    def test_same_message_does_not_wake_twice(self):
        c = self.cfg(stay=0.5)
        self.body = msg("w1", "wake-abcdefgh", self.now).encode()
        self.assertEqual(C.run_check(c), "woke")
        self.assertEqual(C.run_check(C.load_config()), "nothing")
        self.assertTrue(self.gets[-1][0].endswith("since=w1"))

    def test_stay_override_zero_does_not_hold(self):
        self.body = msg("w1", "wake-abcdefgh", self.now).encode()
        self.assertEqual(C.run_check(self.cfg(), stay=0), "woke")
        self.assertEqual(self.states, [])

    def test_ack_failure_does_not_stop(self):
        self.body = msg("w1", "wake-abcdefgh", self.now).encode()

        def bad(url, text, timeout=10):
            raise C.CheckinError("no")
        with mock.patch.object(C, "_http_post", bad):
            self.assertEqual(C.run_check(self.cfg(stay=0.5)), "woke")

    def test_error_is_logged_and_nonzero(self):
        self.get_error = "mailbox unreachable"
        self.cfg()
        rc, _, _ = self.cli("run")
        self.assertEqual(rc, 1)
        self.assertIn("unreachable", C.load_config()["last_error"])

    def test_run_without_config(self):
        rc, _, err = self.cli("run")
        self.assertEqual(rc, 2)
        self.assertIn("enable", err)

    def test_log_is_trimmed(self):
        with open(C.log_path(), "w") as f:
            f.write("x" * (C.LOG_LIMIT + 10) + "\n")
        C.log("hello")
        self.assertLess(os.path.getsize(C.log_path()), C.LOG_LIMIT)

    def test_test_command(self):
        c = self.cfg()
        self.body = msg("t1", c["word"], self.now).encode()
        rc, out, _ = self.cli("test")
        self.assertEqual(rc, 0)
        self.assertEqual(self.posts[0][1], c["word"])
        self.assertEqual(self.states, [])               # no 3 h hold in a test
        self.body = b""
        rc, _, err = self.cli("test")
        self.assertEqual(rc, 1)


class HoldTests(Base):
    def sleeper(self, jump_at=None, jump=0, on_step=None):
        steps = []

        def sl(s):
            steps.append(s)
            self.mono += s
            self.now += s
            if jump_at is not None and len(steps) == jump_at:
                self.now += jump
            if on_step:
                on_step(len(steps))
        return sl

    def test_sleep_detected_releases_and_exits(self):
        self.cfg()
        self.body = msg("w", "wake-abcdefgh", self.now).encode()
        with mock.patch.object(C, "_sleep", self.sleeper(jump_at=3, jump=3600)):
            self.assertEqual(C.keep_awake(3.0), "slept")
        self.assertEqual(self.states[-1], C.ES_CONTINUOUS)
        self.assertFalse(os.path.exists(C.hold_path()))

    def test_a_press_made_while_the_pc_sleeps_after_a_hold_still_wakes_it(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        with mock.patch.object(C, "_sleep", self.sleeper(jump_at=3, jump=600)):   # slept 10 min during the hold
            self.assertEqual(C.run_check(c), "woke")
        resumed = self.now
        c = C.load_config()
        self.assertLess(c["baseline_time"], resumed - 300)        # the floor is the moment before the sleep
        self.now += 600
        self.body = msg("p2", c["word"], int(resumed - 300)).encode()   # pressed while the PC slept
        with mock.patch.object(C, "keep_awake", return_value="none"):
            self.assertEqual(C.run_check(c), "woke")

    def test_forget_during_a_hold_is_not_undone(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()

        def hold(h):
            os.remove(C.config_path())     # `checkin disable --forget` while the hold runs
            return "stopped"
        with mock.patch.object(C, "keep_awake", side_effect=hold):
            C.run_check(c)
        self.assertFalse(os.path.exists(C.config_path()))

    def test_after_a_sleep_the_holder_checks_again_at_once(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        seq = iter(["slept", "none"])

        def hold(h):
            r = next(seq)
            if r == "slept":   # a press arrives while the PC sleeps
                self.body = msg("p2", c["word"], int(self.now) + 30).encode()
                self.now += 60
            return r
        with mock.patch.object(C, "keep_awake", side_effect=hold):
            self.assertEqual(C.run_check(c), "woke")
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("message p2", f.read())

    def test_holds_of_one_run_share_the_budget(self):
        c = self.cfg(stay=12.0)
        self.body = msg("p1", c["word"], self.now).encode()
        asked = []
        seq = iter(["slept", "slept", "slept"])

        def hold(h):
            asked.append(h)
            self.now += h * 3600                                   # the hold used all it was given
            self.body = msg("p%d" % (len(asked) + 1), c["word"], int(self.now)).encode()   # pressed again
            return next(seq)
        with mock.patch.object(C, "keep_awake", side_effect=hold):
            C.run_check(c)
        self.assertEqual(asked[0], 12.0)
        self.assertAlmostEqual(asked[1], C.RUN_BUDGET_H - 12.0, places=3)   # only what is left of the run's budget
        self.assertEqual(len(asked), 2)                                    # then the run ends, never past the limit

    def test_tick_gap_threshold(self):
        def run(gap):
            clocks = iter([(100.0, 100.0), (105.0 + gap, 105.0)] * 400)
            with mock.patch.object(C, "_awake_clocks", side_effect=lambda: next(clocks)),                     mock.patch.object(C, "_sleep", self.sleeper()):
                return C.keep_awake(0.01)
        self.assertEqual(run(8.0), "slept")      # an 8 s sleep right before the next trigger still ends the hold
        self.assertEqual(run(4.0), "done")

    def test_forward_clock_correction_does_not_hide_a_running_holder(self):
        with open(C.hold_path(), "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "start": self.now, "end": self.now + 3600, "ctime": 7}, f)
        self.now += 4 * 3600                          # the clock jumped past the recorded end
        with mock.patch.object(C, "_proc_start", return_value=7):
            self.assertIsNotNone(C.hold_info())

    def test_failed_test_after_an_offline_enable_leaves_no_pending_wake(self):
        self.cfg(baseline_time=self.now - 300, baseline_source="pc")
        t_pub = self.now
        self.get_error = "HTTP 503"
        self.assertEqual(self.cli("test")[0], 1)
        self.get_error = None
        self.now += 600
        c = C.load_config()
        body = C._Body(msg("t", c["word"], int(t_pub)).encode())   # the test's own word (published before its poll)
        body.date = float(self.now)
        self.body = body
        self.assertEqual(C.run_check(c), "nothing")

    def test_small_jump_is_not_sleep(self):
        with mock.patch.object(C, "_sleep", self.sleeper(jump_at=3, jump=30)):
            self.assertEqual(C.keep_awake(0.5), "done")

    def test_clock_correction_is_not_sleep(self):
        t = {"tick": 1000.0, "unb": 1000.0}

        def clocks():
            return t["tick"], t["unb"]

        def sl(s):
            self.mono += s
            self.now += s + 3600                  # w32time fixed the wall clock by an hour
            t["tick"] += s
            t["unb"] += s
        with mock.patch.object(C, "_awake_clocks", clocks), mock.patch.object(C, "_sleep", sl):
            self.assertEqual(C.keep_awake(0.5), "done")

    def test_windows_sleep_gap_detected(self):
        t = {"tick": 1000.0, "unb": 1000.0}
        n = []

        def sl(s):
            n.append(s)
            self.mono += s
            t["tick"] += s + (600 if len(n) == 2 else 0)      # the tick count kept running during sleep
            t["unb"] += s
        with mock.patch.object(C, "_awake_clocks", lambda: (t["tick"], t["unb"])), mock.patch.object(C, "_sleep", sl):
            self.assertEqual(C.keep_awake(3.0), "slept")

    def test_dead_holder_is_not_a_hold(self):
        with open(C.hold_path(), "w") as f:
            json.dump({"pid": 4242, "start": self.now - 10, "end": self.now + 1000}, f)
        self.assertEqual(C.hold_info()["pid"], 4242)
        self.alive = False
        self.assertIsNone(C.hold_info())
        self.assertFalse(C.request_release())
        self.cfg()
        self.assertIn("none (the last holder ended)", self.cli("status")[1])   # shown once ...
        self.assertFalse(os.path.exists(C.hold_path()))                         # ... and the record is removed
        self.assertNotIn("last holder ended", self.cli("release")[1])

    def test_release_stops_holder_via_stop_file(self):
        seen = {}

        def on_step(n):
            if n == 2:
                seen["info"] = C.hold_info()
                self.assertTrue(C.request_release())
        with mock.patch.object(C, "_sleep", self.sleeper(on_step=on_step)):
            self.assertEqual(C.keep_awake(3.0), "stopped")
        self.assertEqual(seen["info"]["pid"], os.getpid())
        self.assertFalse(os.path.exists(C.stop_path()))
        self.assertFalse(os.path.exists(C.hold_path()))

    def test_release_command_without_hold(self):
        rc, out, _ = self.cli("release")
        self.assertEqual(rc, 0)
        self.assertIn("No hold", out)
        self.assertFalse(os.path.exists(C.stop_path()))

    def test_disable_releases_hold(self):
        self.cfg()
        self.run_result = (1, "", "")

        def on_step(n):
            if n == 1:
                self.assertIn("Active hold released", self.cli("disable")[1])
        with mock.patch.object(C, "_sleep", self.sleeper(on_step=on_step)):
            self.assertEqual(C.keep_awake(3.0), "stopped")

    def test_status_shows_hold(self):
        self.cfg()
        out = []
        with mock.patch.object(C, "_sleep", self.sleeper(on_step=lambda n: out.append(self.cli("status")[1]) if n == 1 else None)):
            C.keep_awake(0.5)
        self.assertIn("hold:   active", out[0])

    def test_reused_pid_is_not_the_holder(self):
        self.pstart = 111
        with open(C.hold_path(), "w") as f:
            json.dump({"pid": 4242, "start": self.now - 10, "end": self.now + 1000, "ctime": 111}, f)
        self.assertEqual(C.hold_info()["pid"], 4242)
        self.pstart = 222                      # another process now owns the pid
        self.assertIsNone(C.hold_info())
        self.assertTrue(C.hold_ended())

    def test_hold_records_creation_time(self):
        self.pstart = 777
        seen = []
        with mock.patch.object(C, "_sleep", self.sleeper(on_step=lambda n: seen.append(C._hold_record()) if n == 1 else None)):
            C.keep_awake(0.5)
        self.assertEqual(seen[0]["ctime"], 777)

    def test_stale_hold_ignored(self):
        with open(C.hold_path(), "w") as f:
            f.write('{"pid": 1, "start": 1, "end": 2}')
        self.assertIsNone(C.hold_info())
        self.assertFalse(C.request_release())


class ConfigTests(Base):
    def write(self, **kw):
        c = {"topic": "vw-" + "A" * 32, "word": "wake-abcdefgh", "server": "https://ntfy.sh", "every": 10, "stay": 3.0}
        c.update(kw)
        with open(C.config_path(), "w") as f:
            json.dump(c, f)

    def test_bad_fields_rejected(self):
        for kw in ({"every": 4}, {"every": 61}, {"every": "10"}, {"every": True}, {"stay": 0.1}, {"stay": 25},
                   {"stay": "3"}, {"server": "http://x.org"}, {"server": 5}, {"topic": "vw-short"},
                   {"word": "a b"}, {"last_id": 5}, {"last_check": "x"}, {"last_msg_time": None},
                   {"baseline_time": True}, {"wake_grace": -1}):
            self.write(**kw)
            with self.assertRaises(C.CheckinError, msg=str(kw)):
                C.load_config()

    def test_good_file_loads(self):
        self.write(last_id="abc", last_check=1.5, last_msg_time=3, stay=0.5, every=60)
        self.assertEqual(C.load_config()["every"], 60)

    def test_bad_file_logged_in_run_and_shown_in_status(self):
        self.write(every=1)
        rc, _, err = self.cli("run")
        self.assertEqual(rc, 2)
        self.assertIn("every", err)
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("config error", f.read())
        rc, _, err = self.cli("status")
        self.assertEqual(rc, 2)
        self.assertIn("every", err)

    def test_enable_records_baseline(self):
        self.body = (msg("old", "wake-abcdefgh", self.now - 30) + "\n").encode()
        self.assertEqual(self.cli("enable")[0], 0)
        c = C.load_config()
        self.assertEqual(c["last_id"], "old")
        self.assertNotIn("baseline_time", c)
        self.assertEqual(C.run_check(c, stay=0), "nothing")

    def test_enable_unreachable_sets_baseline_time(self):
        self.get_error = "down"
        rc, out, _ = self.cli("enable")
        self.assertEqual(rc, 0)
        self.assertEqual(C.load_config()["baseline_time"], self.now)
        self.assertIn("checkin release", out)


class FastClockTests(Base):
    def test_pc_baseline_replaced_by_server_clock(self):
        real = self.now
        self.now = real + 1800                 # PC clock 30 min fast
        self.get_error = "down"
        self.assertEqual(self.cli("enable")[0], 0)
        c = C.load_config()
        self.assertEqual((c["baseline_time"], c["baseline_source"]), (self.now, "pc"))
        self.get_error = None
        body = C._Body(msg("p", c["word"], real + 10).encode())
        body.date = float(real + 20)
        self.body = body
        self.assertEqual(C.run_check(c, stay=0), "woke")
        c = C.load_config()
        self.assertEqual((c["baseline_time"], c["baseline_source"]), (real + 20 - 60, "server"))

    def test_press_between_offline_enable_and_first_good_poll_is_kept(self):
        real = self.now
        self.get_error = "down"
        self.assertEqual(self.cli("enable")[0], 0)     # offline: PC-clock baseline at real
        self.get_error = None
        c = C.load_config()
        self.now = real + 600                          # first good poll 10 min after enable
        body = C._Body(msg("p2", c["word"], real + 120).encode())   # pressed 2 min after enable
        body.date = float(real + 600)
        self.body = body
        self.assertEqual(C.run_check(c, stay=0), "woke")

    def test_unreadable_process_with_recorded_ctime_is_not_the_holder(self):
        with mock.patch.object(C, "_pid_alive", return_value=True), mock.patch.object(C, "_proc_start", return_value=None):
            self.assertFalse(C._holder_alive({"pid": 4, "ctime": 5}))

    def test_baseline_drop_is_logged(self):
        c = self.cfg(baseline_time=self.now - 5, baseline_source="server")
        self.body = msg("o", "wake-abcdefgh", self.now - 6).encode()
        self.assertIsNone(C.poll_once(c))
        with open(C.log_path(), encoding="utf-8") as f:
            self.assertIn("ignored: older than the baseline", f.read())


class StatusDisableTests(Base):
    XML = ("<Task><Triggers><TimeTrigger><Repetition><Interval>PT10M</Interval></Repetition></TimeTrigger></Triggers>"
           "<Settings><WakeToRun>true</WakeToRun></Settings></Task>")

    def test_mask(self):
        t = "vw-" + "abcdefghij" * 3
        self.assertNotIn(t, C.mask(t))
        self.assertTrue(C.mask(t).startswith("vw-ab"))
        rc, out, _ = self.cli("status")
        self.assertIn("not set up", out)

    def test_status_masks_topic_and_hides_word(self):
        c = self.cfg(last_check=self.now, last_wake=self.now - 60)
        self.run_result = (0, self.XML, "")
        rc, out, _ = self.cli("status")
        self.assertEqual(rc, 0)
        self.assertNotIn(c["topic"], out)
        self.assertNotIn(c["word"], out)
        self.assertIn("present, every 10 min, wakes the PC: yes", out)
        self.assertIn("last check:", out)

    def test_status_task_absent(self):
        self.cfg()
        self.run_result = (1, "", "ERROR")
        self.assertIn("absent", self.cli("status")[1])

    def test_disable_keeps_config(self):
        self.cfg()
        self.run_result = (0, self.XML, "")
        rc, out, _ = self.cli("disable")
        self.assertEqual(rc, 0)
        self.assertEqual(self.runs[-1], C.schtasks_delete_argv())
        self.assertIsNotNone(C.load_config())

    def test_disable_forget(self):
        self.cfg()
        self.run_result = (0, self.XML, "")
        self.assertEqual(self.cli("disable", "--forget")[0], 0)
        self.assertFalse(os.path.exists(C.config_path()))

    def test_disable_without_task_does_not_call_delete(self):
        self.run_result = (1, "", "no task")
        self.assertEqual(self.cli("disable")[0], 0)
        self.assertNotIn(C.schtasks_delete_argv(), self.runs)

    def test_status_and_doctor_respect_disabled(self):
        self.cfg(disabled=True)
        self.run_result = (1, "", "no task")
        self.assertIn("disabled (run `checkin enable` to turn it back on)", self.cli("status")[1])
        c = C.doctor_checks(self.fake_run, force=True)
        self.assertEqual([(x["id"], x["status"]) for x in c], [("checkin_task", "ok")])
        self.assertIn("disabled by the user", c[0]["what"])

    def test_test_refuses_when_disabled(self):
        self.cfg(disabled=True)
        rc, out, err = self.cli("test")
        self.assertEqual(rc, 2)
        self.assertIn("check-in is disabled; run `checkin enable`", err)
        self.assertEqual(self.posts, [])

    def test_test_survives_a_failing_save(self):
        self.cfg()
        real = C.save_config

        def failing(cfg):
            raise C.CheckinError("locked")
        with mock.patch.object(C, "run_check", return_value="nothing"), \
                mock.patch.object(C, "save_config", failing):
            rc, out, err = self.cli("test")
        self.assertEqual(rc, 1)
        self.assertIn("FAILED", err)
        with open(os.path.join(self.tmp.name, "checkin.log"), encoding="utf-8") as f:
            self.assertIn("could not move the floor: locked", f.read())

    def test_hold_end_retries_once_then_logs(self):
        c = self.cfg()
        self.body = msg("p1", c["word"], self.now).encode()
        real = C.save_config
        state = {"held": False, "fails": 0}

        def hold(h):
            state["held"] = True
            return "done"

        def flaky(cfg):
            if state["held"]:
                state["fails"] += 1
                raise C.CheckinError("locked")
            return real(cfg)
        with mock.patch.object(C, "keep_awake", hold), mock.patch.object(C, "save_config", flaky):
            self.assertEqual(C.run_check(c), "woke")
        self.assertEqual(state["fails"], 2)
        self.assertIn(1, self.sleeps)
        with open(os.path.join(self.tmp.name, "checkin.log"), encoding="utf-8") as f:
            self.assertIn("could not move the floor: locked", f.read())

    def test_concurrent_saves_do_not_collide(self):
        import threading
        c = self.cfg()
        errs = []

        def work(n):
            try:
                for i in range(25):
                    C.save_config(dict(c, every=10 + n))
            except Exception as e:   # noqa
                errs.append(e)
        ts = [threading.Thread(target=work, args=(n,)) for n in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errs, [])
        self.assertEqual([f for f in os.listdir(self.tmp.name) if f.endswith(".tmp")], [])

    def test_failed_save_removes_its_temp_file(self):
        c = self.cfg()
        with mock.patch.object(C.os, "replace", side_effect=PermissionError(5, "denied")):
            with self.assertRaises(C.CheckinError):
                C.save_config(c)
        self.assertEqual([f for f in os.listdir(self.tmp.name) if f.endswith(".tmp")], [])

    def test_damaged_config(self):
        with open(C.config_path(), "w") as f:
            f.write("{}")
        self.assertEqual(self.cli("run")[0], 2)


POWERCFG_A = """The following sleep states are available on this system:
    Standby (S3)
    Hibernate
    Hybrid Sleep

The following sleep states are not available on this system:
    Standby (S1)
        The system firmware does not support this standby state.
    Standby (S0 Low Power Idle)
        The system firmware does not support this standby state.
"""
POWERCFG_NO_S3 = """The following sleep states are available on this system:
    Hibernate

The following sleep states are not available on this system:
    Standby (S3)
        The system firmware does not support this standby state.
"""


def idx(n):
    return "  Current AC Power Setting Index: 0x%08x\n  Current DC Power Setting Index: 0x00000000\n" % n


class DoctorTests(Base):
    def run_with(self, task_xml=StatusDisableTests.XML, rtc=1, a=POWERCFG_A, hib=0, standby=1800, unattend=120):
        def run(argv):
            self.runs.append(argv)
            exe = os.path.basename(argv[0]).lower()
            assert os.path.isabs(argv[0])
            if exe == "schtasks.exe":
                return (0, task_xml, "") if task_xml else (1, "", "not found")
            if argv[1:] == ["/a"]:
                return 0, a, ""
            if argv[-1] == "RTCWAKE":
                return 0, idx(rtc), ""
            if argv[-1] == "STANDBYIDLE":
                return 0, idx(standby), ""
            if argv[-1] == "UNATTENDSLEEP":
                return (0, idx(unattend), "") if unattend is not None else (1, "", "hidden")
            if argv[-1] == "HIBERNATEIDLE":
                return 0, idx(hib), ""
            raise AssertionError(argv)
        return {c["id"]: c for c in C.doctor_checks(run, force=True)}

    def test_all_ok(self):
        by = self.run_with()
        self.assertEqual([c["status"] for c in by.values()], ["ok"] * 6)

    def test_task_pointing_to_a_removed_plugin_version_fails(self):
        gone = os.path.join(self.tmp.name if hasattr(self, "tmp") else os.getcwd(), "old-version-gone")
        xml = StatusDisableTests.XML.replace("<Settings>", "<Actions><Exec><Command>%s</Command><WorkingDirectory>%s"
                                             "</WorkingDirectory></Exec></Actions><Settings>"
                                             % (os.path.join(gone, "pythonw.exe"), gone))
        by = self.run_with(task_xml=xml)
        self.assertEqual(by["checkin_paths"]["status"], "FAIL")
        self.assertIn("checkin enable", by["checkin_paths"]["fix"])
        self.assertNotIn("run: vobank-wake checkin", by["checkin_paths"]["fix"])   # the launcher by its full path

    def test_unreadable_non_ascii_task_path_is_not_reported_missing(self):
        xml = StatusDisableTests.XML.replace("<Settings>", r"<Actions><Exec><Command>C:\Users\?????\pythonw.exe"
                                             r"</Command><WorkingDirectory>C:\Users\?????\wake</WorkingDirectory>"
                                             r"</Exec></Actions><Settings>")
        self.assertNotIn("checkin_paths", self.run_with(task_xml=xml))

    def test_damaged_config_recovers_with_rotate(self):
        os.makedirs(os.path.dirname(C.config_path()), exist_ok=True)
        with open(C.config_path(), "w", encoding="utf-8") as f:
            f.write("{broken")
        by = self.run_with()
        fix = by["checkin_config"]["fix"]
        self.assertIn("checkin enable --rotate", fix)            # the flag sits inside the command, not after it
        rc, out, err = self.cli("enable")
        self.assertNotEqual(rc, 0)
        self.assertIn("--rotate", err + out)
        rc, out, err = self.cli("enable", "--rotate")
        self.assertEqual(rc, 0, err)
        self.assertIsNotNone(C.load_config())

    def test_absent_without_config_and_not_forced(self):
        self.assertEqual(C.doctor_checks(lambda a: self.fail("must not run")), [])

    def test_configured_missing_task_fails(self):
        self.cfg()
        by = {c["id"]: c for c in C.doctor_checks(self._r(None))}
        self.assertEqual(by["checkin_task"]["status"], "FAIL")

    def _r(self, task_xml):
        def run(argv):
            if os.path.basename(argv[0]).lower() == "schtasks.exe":
                return (0, task_xml, "") if task_xml else (1, "", "")
            return 0, idx(1) if "RTCWAKE" in argv else (POWERCFG_A if argv[1:] == ["/a"] else idx(0)), ""
        return run

    def test_wake_to_run_off(self):
        by = self.run_with(task_xml=StatusDisableTests.XML.replace("true", "false"))
        self.assertEqual(by["checkin_task"]["status"], "FAIL")

    def test_wake_timers_disabled_or_important_only(self):
        self.assertEqual(self.run_with(rtc=0)["checkin_wake_timers"]["status"], "FAIL")
        self.assertEqual(self.run_with(rtc=2)["checkin_wake_timers"]["status"], "FAIL")

    def test_no_s3(self):
        self.assertEqual(self.run_with(a=POWERCFG_NO_S3)["checkin_sleep"]["status"], "FAIL")

    def test_modern_standby_warns(self):
        a = "The following sleep states are available on this system:\n    Standby (S0 Low Power Idle) Network Connected\n"
        self.assertEqual(self.run_with(a=a)["checkin_sleep"]["status"], "warn")

    def test_hibernate_pitfall(self):
        c = self.run_with(hib=1800)["checkin_hibernate"]
        self.assertEqual(c["status"], "warn")
        self.assertIn("30 min", c["what"])

    def test_sleep_after_never_warns(self):
        c = self.run_with(standby=0)["checkin_sleep_after"]
        self.assertEqual(c["status"], "warn")
        self.assertIn("Never", c["what"])
        self.assertIn("powercfg /change standby-timeout-ac 30", c["fix"])
        self.assertIn("administrator", c["fix"])
        self.assertEqual(self.run_with(standby=1800)["checkin_sleep_after"]["status"], "ok")

    def test_unattended_zero_warns_and_unreadable_skipped(self):
        self.assertEqual(self.run_with(unattend=0)["checkin_unattended"]["status"], "warn")
        self.assertNotIn("checkin_unattended", self.run_with(unattend=None))

    def test_read_only(self):
        self.run_with()
        for argv in self.runs:
            self.assertNotIn("/setacvalueindex", argv)
            self.assertNotIn("/Create", argv)
            self.assertNotIn("/Delete", argv)


if __name__ == "__main__":
    unittest.main()


class OutputEncodingTests(Base):
    def test_cp1252_pipe_does_not_crash(self):
        import sys
        from vobank_wake import __main__ as M
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            rc = M.main(["checkin", "status"])
            print("dots ⋮")
            out.flush()
        self.assertEqual(rc, 0)
        self.assertIn(b"dots ?", raw.getvalue())
        self.assertEqual(out.encoding, "cp1252")
