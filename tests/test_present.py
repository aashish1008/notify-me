import base64
import json
import re
import subprocess
import unittest
from types import SimpleNamespace
from tests import helpers  # noqa: F401
from notify_me.present import show
from notify_me.state import Alert

HOSTILE = ["'; calc; $(whoami) \"<x>&", "Projét. 日本 (1)", "`n$payload\n'@"]


class PresentTest(unittest.TestCase):
    def setUp(self):
        self.calls, self.logs, self.reply = [], [], "shown\r\n"

    def run_stub(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(stdout=self.reply, returncode=0)

    def show(self, title="t", body="b", quiet=False, sound=True, needs_user=False, tools=("powershell.exe",)):
        return show(Alert("e", title, body, needs_user), quiet, sound, run=self.run_stub,
                    which=lambda n: "/bin/" + n if n in tools else None, log=self.logs.append)

    def payload(self):
        script = self.calls[-1][1]["input"]
        return script, json.loads(base64.b64decode(re.match(r"\$payload = '([A-Za-z0-9+/=]+)'\n", script)[1]))

    def test_text_never_in_script(self):
        for text in HOSTILE:
            self.show(title=text, body=text)
            script, data = self.payload()
            self.assertNotIn(text, script)
            self.assertEqual((data["title"], data["body"]), (text, text))

    def test_arguments(self):
        self.show(quiet=True, needs_user=True)
        cmd, kw = self.calls[0]
        self.assertEqual(cmd, ["/bin/powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "-"])
        self.assertEqual(kw["timeout"], 20)
        self.assertEqual({k: v for k, v in self.payload()[1].items() if k not in ("title", "body")},
                         {"check": True, "sound": True, "needsUser": True})

    def test_results(self):
        for reply, want in (("shown\r\n", "shown"), ("quiet\n", "quiet"), ("", "failed"), ("error\n", "failed")):
            self.reply = reply
            self.assertEqual(self.show(), want)

    def test_failure_is_not_retried(self):
        for error in (subprocess.TimeoutExpired("x", 20), OSError("SECRET")):
            self.calls, self.reply = [], error
            self.assertEqual((self.show(title="SECRET"), len(self.calls)), ("failed", 1))
        self.assertNotIn("SECRET", repr(self.logs))

    def test_linux(self):
        self.assertEqual(self.show("-t", "a <b> & c", tools=("notify-send",), needs_user=True), "shown")
        self.assertEqual(self.calls[0][0], ["/bin/notify-send", "--app-name=notify-me", "--urgency=critical",
                                            "--", "-t", "a &lt;b&gt; &amp; c"])

    def test_nothing_available(self):
        self.assertEqual(self.show(tools=()), "failed")
        self.assertEqual(self.logs, ["notify-send is missing. Install it with: sudo apt install libnotify-bin"])

    def test_unreadable_output_is_a_failure_not_a_crash(self):
        def run(cmd, **kw):
            kw.pop("input"), kw.pop("cwd")
            return subprocess.run(["printf", "Acc\\350s refus\\351"], **kw)
        result = show(Alert("e", "t", "b", False), False, True, run=run, which=lambda n: "/bin/" + n)
        self.assertEqual(result, "failed")
