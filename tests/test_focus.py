import json
import subprocess
import unittest
from types import SimpleNamespace
from tests import helpers  # noqa: F401
from notify_me.focus import PaneView, herdr_pane, quiet_if_terminal


def replies(text, code=0):
    return lambda *a, **k: SimpleNamespace(stdout=text, returncode=code)


class FocusTest(unittest.TestCase):
    def test_reads_pane(self):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw["timeout"]))
            return replies(json.dumps({"result": {"pane": {"focused": True, "agent_status": "blocked"}}}))()
        self.assertEqual(herdr_pane("w1:p1", run), PaneView(True, "blocked"))
        self.assertEqual(calls, [(["herdr", "pane", "get", "w1:p1"], 2)])

    def test_unknown_when_anything_fails(self):
        def raises(error):
            def run(*a, **k):
                raise error
            return run
        for run in (raises(FileNotFoundError()), raises(subprocess.TimeoutExpired("herdr", 2)), replies("nonsense"),
                    replies("{}"), replies("[]"), replies('{"result":{"pane":{"focused":"yes"}}}'), replies("", 1)):
            self.assertEqual(herdr_pane("w1:p1", run), PaneView(None, None))
        self.assertEqual(herdr_pane(None, raises(AssertionError("must not run"))), PaneView(None, None))

    def test_quiet_only_when_pane_focused(self):
        for focused, force, want in ((True, False, True), (True, True, False), (False, False, False), (None, False, False)):
            self.assertEqual(quiet_if_terminal(PaneView(focused, None), force), want)
