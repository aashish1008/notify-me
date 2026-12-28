import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from tests import helpers
from notify_me.state import Alert, Pending, Session, SessionStore, Subagent


class StateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "data"
        self.store = SessionStore(self.dir)

    def test_round_trip(self):
        full = Session(
            session_id="s", project="orbit", title="T", transcript_path="/t", herdr_pane="w1:p1",
            claude_pid=9, task_started=1.5, last_activity=2.5, running_tools={"id": "npm test"},
            launches=[{"id": "x", "type": "a", "description": "d"}],
            subagents={"a1": Subagent("a1", "Explore", "Find", True, 1.0)},
            pending=[Pending("p", "permission", "a1", "Bash", "h", "Command: x", 3.0, True)],
            outbox=[Alert("e", "t", "b", True, True, "p")], finished=["a1"],
            completing={"at": 1.0, "shells": 2}, stall_alerted=True, ended=True, transcript_offset=7)
        with self.store.locked("s") as s:
            s.__dict__.update(full.__dict__)
        with self.store.locked("s") as s:
            self.assertEqual(s, full)

    def test_parallel_writers(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from pathlib import Path\n"
                "from notify_me.state import SessionStore, Subagent\n"
                "with SessionStore(Path(sys.argv[2])).locked('s') as s:\n"
                "    s.subagents[sys.argv[3]] = Subagent(sys.argv[3], 't', None, True, 0.0)\n")
        jobs = [subprocess.Popen([sys.executable, "-c", code, str(helpers.ROOT / "scripts"),
                                  str(self.dir), str(i)]) for i in range(20)]
        self.assertEqual([j.wait(30) for j in jobs], [0] * 20)
        with self.store.locked("s") as s:
            self.assertEqual(len(s.subagents), 20)

    def test_corrupt_file_starts_fresh(self):
        for text in ("{bad", "[]", '{"pending": 3}', '{"subagents": {"a": 1}}', ""):
            with self.subTest(text):
                with self.store.locked("s") as s:
                    s.project = "old"
                self.store.path("s").write_text(text)
                with self.store.locked("s") as s:
                    self.assertEqual(s, Session(session_id="s"))

    def test_session_id_cannot_escape_folder(self):
        with self.store.locked("../../x") as s:
            s.project = "p"
        outside = [p for p in self.dir.parent.rglob("*") if p.is_file() and self.dir not in p.parents]
        self.assertEqual(outside, [])

    def test_files_are_private(self):
        with self.store.locked("s"):
            pass
        for p in self.dir.rglob("*"):
            if p.is_file():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600, p)

    def test_delete(self):
        with self.store.locked("s"):
            pass
        self.store.delete("s")
        self.assertFalse(self.store.path("s").exists())
        self.store.delete("s")

    def test_sweep(self):
        for name, hours in (("old", 25), ("new", 23)):
            with self.store.locked(name):
                pass
            for p in self.dir.rglob(self.store.path(name).stem + ".*"):
                os.utime(p, (1_000_000 - hours * 3600,) * 2)
        self.store.sweep(1_000_000)
        self.assertFalse(self.store.path("old").exists())
        self.assertTrue(self.store.path("new").exists())

    def test_sweep_keeps_lock_of_active_session(self):
        with self.store.locked("s"):
            pass
        os.utime(self.store.path("s", ".lock"), (1, 1))
        os.utime(self.store.path("s"), (1_000_000, 1_000_000))
        self.store.sweep(1_000_000)
        self.assertTrue(self.store.path("s", ".lock").exists())

    def test_unchanged_session_is_not_rewritten(self):
        with self.store.locked("s") as s:
            s.project = "p"
        os.utime(self.store.path("s"), (1, 1))
        with self.store.locked("s"):
            pass
        self.assertEqual(self.store.path("s").stat().st_mtime, 1)
        with self.store.locked("s") as s:
            s.project = "q"
        self.assertGreater(self.store.path("s").stat().st_mtime, 1)
