import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from tests.helpers import fixture
from notify_me import events, watcher
from notify_me.config import Settings
from notify_me.focus import PaneView
from notify_me.state import SessionStore

CFG = Settings()
T0 = 1_000_000.0


def marker(at, text="[Request interrupted by user for tool use]", kind="user"):
    stamp = datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")
    return json.dumps({"type": kind, "timestamp": stamp, "message": {"content": [{"type": "text", "text": text}]}}) + "\n"


class WatcherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SessionStore(Path(tmp.name))
        self.transcript = Path(tmp.name) / "t.jsonl"
        self.transcript.write_text("")
        os.utime(self.transcript, (1, 1))
        self.now, self.view, self.shown, self.script = T0, PaneView(False, "blocked"), [], []
        self.nap_in_present, self.fail_first = 0, False

    def event(self, name, **changes):
        with self.store.locked("s") as s:
            events.apply(s, fixture(name, transcript_path=str(self.transcript), **changes), self.now, CFG)

    def at(self, seconds, action):
        self.script.append((T0 + seconds, action))
        self.script.sort(key=lambda x: x[0])

    def run_until(self, seconds, cfg=CFG):
        """Run the real loop on a pretend clock; stops at the given second."""
        class Stop(Exception):
            pass

        def sleep(n):
            self.now += n
            while self.script and self.script[0][0] <= self.now:
                self.script.pop(0)[1]()
            if self.now > T0 + seconds:
                raise Stop

        def present(alert, quiet, sound, log=None):
            if self.fail_first:
                self.fail_first = False
                raise RuntimeError
            self.now, self.nap_in_present = self.now + self.nap_in_present, 0
            self.shown.append((round(self.now - T0), alert.event, quiet))
            return "shown"
        try:
            watcher.run(self.store, "s", cfg, clock=lambda: self.now, sleep=sleep,
                        look=lambda pane: self.view, present=present)
            return "exited"
        except Stop:
            return "running"

    def of(self, event):
        return [t for t, e, _ in self.shown if e == event]

    def test_reminder_once_at_five_minutes(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.run_until(1500)
        self.assertEqual((self.of("Permission required"), self.of("Still waiting")), ([0], [300]))
        self.assertEqual(self.of("Possible stall"), [])

    def test_reminder_ignores_focus(self):
        self.view = PaneView(True, "blocked")
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.run_until(310)
        self.assertEqual([(e, q) for _, e, q in self.shown], [("Permission required", True), ("Still waiting", False)])

    def test_reminder_skipped_when_herdr_says_not_blocked(self):
        self.view = PaneView(False, "working")
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.run_until(320)
        self.assertEqual(self.of("Still waiting"), [])
        with self.store.locked("s") as s:
            self.assertEqual(s.pending, [])

    def test_stall_once_per_quiet_period(self):
        self.event("UserPromptSubmit")
        self.at(1000, lambda: self.event("PreToolUse"))
        self.run_until(3000)
        self.assertEqual(self.of("Possible stall"), [600, 1600])

    def test_transcript_growth_counts_as_activity(self):
        self.event("UserPromptSubmit")
        self.at(400, lambda: os.utime(self.transcript, (self.now, self.now)))
        self.run_until(1100)
        self.assertEqual(self.of("Possible stall"), [1000])

    def test_zero_minutes_turns_timers_off(self):
        self.event("UserPromptSubmit")
        off = Settings(reminder_minutes=0, stall_minutes=0)
        self.run_until(1000, off)
        self.event("PermissionRequest")
        self.run_until(2500, off)
        self.assertEqual({e for _, e, _ in self.shown}, {"Permission required"})

    def test_sleep_gap_shifts_timers(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")

        def nap():
            self.now += 7200
        self.at(100, nap)
        self.run_until(7200 + 290)
        self.assertEqual(self.of("Still waiting"), [])
        self.run_until(7200 + 310)
        self.assertAlmostEqual(self.of("Still waiting")[0], 7500, delta=1)

    def test_request_made_right_after_waking_is_not_delayed(self):
        self.event("UserPromptSubmit")

        def nap():
            self.now += 7200
            self.event("PermissionRequest")
        self.at(100, nap)
        self.run_until(7200 + 420)
        self.assertEqual(self.of("Still waiting"), [7600])

    def test_answered_request_not_shown(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.event("PostToolUse")
        self.run_until(5)
        self.assertEqual(self.shown, [])

    def test_interrupt_stops_timers_and_watcher(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.at(20, lambda: self.transcript.write_text(marker(self.now)))
        self.assertEqual(self.run_until(2000), "exited")
        self.assertEqual([e for _, e, _ in self.shown], ["Permission required"])

    def test_old_or_quoted_interrupt_ignored(self):
        self.transcript.write_text(marker(T0 - 50) + marker(T0 + 50, "why [Request interrupted by user]?")
                                   + marker(T0 + 50, kind="assistant") + "not json\n" + marker(T0 + 50)[:-20])
        self.event("UserPromptSubmit")
        self.assertEqual(self.run_until(60), "running")

    def test_completion_then_exit_keeps_state(self):
        self.event("UserPromptSubmit")
        self.event("Stop", background_tasks=[])
        self.assertEqual(self.run_until(60), "exited")
        self.assertEqual(self.shown, [(2, "Task completed", False)])
        self.assertTrue(self.store.path("s").exists())

    def test_session_end_deletes_state_and_drops_alerts(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.event("SessionEnd")
        self.assertEqual((self.run_until(5), self.shown), ("exited", []))
        self.assertFalse(self.store.path("s").exists())

    def test_exits_when_claude_is_gone(self):
        self.event("UserPromptSubmit")
        done = subprocess.Popen(["true"])
        done.wait()
        for pid in (done.pid, os.getpid()):  # Gone, and reused by another program.
            with self.store.locked("s") as s:
                s.claude_pid, s.task_started = pid, T0
            self.assertEqual(self.run_until(5), "exited")
            self.assertFalse(self.store.path("s").exists())

    def test_single_watcher(self):
        self.event("UserPromptSubmit")
        lock = watcher.claim(self.store, "s")
        self.assertIsNotNone(lock)
        self.assertEqual(self.run_until(5), "exited")
        with mock.patch.object(subprocess, "Popen") as spawn:
            watcher.ensure_running(self.store, "s", ["x"])
            spawn.assert_not_called()
            os.close(lock)
            watcher.ensure_running(self.store, "s", ["x"])
            self.assertEqual(spawn.call_args[0][0], ["x"])
            self.assertTrue(spawn.call_args[1]["start_new_session"])

    def test_event_saved_as_watcher_exits_is_not_lost(self):
        """Whenever the session lock is free, either a watcher runs or its lock is free."""
        real, seen = watcher.release, []

        def release(lock):
            real(lock)
            code = ("import fcntl,os,sys\nf=os.open(sys.argv[1],os.O_RDWR)\n"
                    "try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB); print('free')\n"
                    "except OSError: print('held')")
            seen.append(subprocess.run([sys.executable, "-c", code, str(self.store.path("s", ".lock"))],
                                       capture_output=True, text=True).stdout.strip())
        with mock.patch.object(watcher, "release", release):
            self.assertEqual(self.run_until(5), "exited")
        self.assertEqual(seen, ["held"])

    def test_sleep_while_showing_an_alert(self):
        """The lid closes while PowerShell is still showing the first alert."""
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.nap_in_present = 7200
        self.run_until(7200 + 250)
        self.assertEqual([e for _, e, _ in self.shown], ["Permission required"])

    def test_old_interrupt_ignored_when_enabled_mid_session(self):
        self.transcript.write_text(marker(T0 - 3600))
        self.event("PermissionRequest")
        self.run_until(5)
        self.assertEqual([e for _, e, _ in self.shown], ["Permission required"])

    def test_unknown_herdr_status_still_reminds(self):
        self.view = PaneView(False, "unknown")
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.run_until(310)
        self.assertEqual(self.of("Still waiting"), [300])

    def test_one_failing_alert_does_not_stop_the_rest(self):
        self.event("UserPromptSubmit")
        self.event("PermissionRequest")
        self.event("PermissionRequest", agent_id="a")
        self.fail_first = True
        self.assertEqual(self.run_until(5), "running")
        self.assertEqual([e for _, e, _ in self.shown], ["Permission required"])
