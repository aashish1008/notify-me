import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from tests.helpers import ROOT, fixture
from notify_me.config import PREFIX, Settings

SCRIPT = ROOT / "scripts" / "notify.py"
POWERSHELL = """#!/usr/bin/env python3
import base64, os, re, sys
data = base64.b64decode(re.match(r"\\$payload = '([^']+)'", sys.stdin.read())[1]).decode()
with open(os.environ["SHOWN"], "a") as f: f.write(data + "\\n")
print("shown")
"""
HERDR = """#!/bin/sh
echo '{"result":{"pane":{"focused":true,"agent_status":"blocked"}}}'
"""


class PluginCase(unittest.TestCase):
    """Runs the real script with stand-ins for herdr and PowerShell."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "bin").mkdir()
        for name, text in (("powershell.exe", POWERSHELL), ("herdr", HERDR)):
            (self.tmp / "bin" / name).write_text(text)
            (self.tmp / "bin" / name).chmod(0o755)
        self.env = {"PATH": f"{self.tmp / 'bin'}:/usr/bin:/bin", "HOME": str(self.tmp),
                    "SHOWN": str(self.tmp / "shown"), "CLAUDE_PLUGIN_DATA": str(self.tmp / "data"),
                    "CLAUDE_CODE_ENTRYPOINT": "cli", "HERDR_PANE_ID": "w1:p1"}

    def hook(self, stdin):
        text = stdin if isinstance(stdin, str) else json.dumps(stdin)
        return subprocess.run([sys.executable, str(SCRIPT), "hook"], input=text, env=self.env,
                              capture_output=True, text=True, timeout=10)

    def send(self, name, **changes):
        changes.setdefault("transcript_path", str(self.tmp / "none.jsonl"))
        r = self.hook(fixture(name, **changes))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def shown(self):
        path = self.tmp / "shown"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def wait(self, check, seconds=10):
        end = time.time() + seconds
        while time.time() < end:
            if check():
                return
            time.sleep(0.05)
        self.fail(f"timed out; shown: {self.shown()}")

class EndToEndTest(PluginCase):
    def test_full_session(self):
        self.send("UserPromptSubmit")
        self.send("PreToolUse")
        self.send("PermissionRequest")
        self.wait(lambda: len(self.shown()) == 1)
        self.send("PostToolUse")
        start = fixture("SubagentStart")
        self.send("PreToolUse-Agent")
        self.send("PostToolUse-Agent")
        self.send("SubagentStart")
        self.send("SubagentStop", agent_id=start["agent_id"])
        self.wait(lambda: len(self.shown()) == 2)
        self.send("UserPromptSubmit-automatic")
        self.send("Stop")
        self.wait(lambda: len(self.shown()) == 3)
        self.assertEqual([a["title"] for a in self.shown()],
                         ["orbit | Permission required", "orbit | Subagent completed", "orbit | Task completed"])
        self.assertIn("Task: List five colours", self.shown()[1]["body"])
        self.assertTrue(all(a["check"] for a in self.shown()))
        self.send("SessionEnd")
        self.wait(lambda: not list((self.tmp / "data").rglob("*.json")))

    def test_hook_is_silent_and_safe(self):
        for text in ("", "{bad", "[]", "null", "{}", '{"hook_event_name":"PreToolUse"}', '{"session_id":5}'):
            r = self.hook(text)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), text)
        self.env["CLAUDE_PLUGIN_DATA"] = "/proc/nope"
        self.send("UserPromptSubmit")

    def test_non_interactive_sends_nothing(self):
        self.env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.send("UserPromptSubmit")
        self.send("PermissionRequest")
        self.assertFalse((self.tmp / "data").exists())

    def test_log_is_capped(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from notify_me.log import logger
        write = logger(self.tmp / "logs")
        for i in range(4000):
            write(f"{i} " + "x" * 100)
        log = self.tmp / "logs" / "notify-me.log"
        self.assertLessEqual(log.stat().st_size, 256 * 1024)
        self.assertIn("3999 ", log.read_text())

    def test_sample_alert(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--test"], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((len(self.shown()), self.shown()[0]["test"]), (1, True))
        self.assertIn("herdr pane focused: True", r.stdout)
        self.assertIn("result: shown", r.stdout)

    def test_manifests(self):
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual((plugin["name"], market["name"]), ("notify-me", "notify-me-plugins"))
        self.assertEqual([p["name"] for p in market["plugins"]], ["notify-me"])
        self.assertEqual({k: v["default"] for k, v in plugin["userConfig"].items()}, vars(Settings.from_env({})))
        off = {PREFIX + k.upper(): "0" for k in plugin["userConfig"]}
        self.assertFalse(any(vars(Settings.from_env(off)).values()))

    def test_hooks_cover_every_event(self):
        from notify_me.events import HANDLERS
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), set(HANDLERS))

    def test_missing_script_never_blocks_claude(self):
        """Exit code 2 would tell Claude Code to block the action."""
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
        self.env["CLAUDE_PLUGIN_ROOT"] = "/nowhere"
        for name, groups in hooks.items():
            command = groups[0]["hooks"][0]["command"]
            r = subprocess.run(["sh", "-c", command], input="{}", env=self.env, capture_output=True, text=True)
            self.assertEqual((name, r.returncode, r.stdout), (name, 0, ""))
