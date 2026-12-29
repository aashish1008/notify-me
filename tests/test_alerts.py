import unittest
from tests import helpers  # noqa: F401
from notify_me import alerts
from notify_me.config import Settings
from notify_me.state import Pending, Session, Subagent

CFG = Settings()
PRIVATE = Settings(show_details=False)


def session(**kw):
    s = Session(session_id="s", project="orbit", task_started=0.0)
    s.subagents = {"a": Subagent("a", "Explore", "Research notification tools", False, 0.0),
                   "b": Subagent("b", "Plan", "Draft design", True, 0.0)}
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def pending(kind="permission", tool="Bash", detail="Command: npm install"):
    return Pending("p", kind, None, tool, "h", detail, 0.0)


class AlertsTest(unittest.TestCase):
    def check(self, alert, title, body):
        self.assertEqual((alert.title, alert.body), (title, body))

    def test_elapsed(self):
        for seconds, text in ((0, "0s"), (42, "42s"), (59.9, "59s"), (252, "4m 12s"),
                              (543, "9m 03s"), (3840, "1h 04m"), (-5, "0s")):
            self.assertEqual(alerts.elapsed(seconds), text)

    def test_subagent(self):
        s = session()
        a = alerts.subagents_completed(s, [s.subagents["a"]], 252, CFG)
        self.check(a, "orbit | Subagent completed",
                   "Task: Research notification tools\nProgress: 1/2 subagents | Elapsed: 4m 12s")
        self.assertFalse(a.needs_user)

    def test_subagents_together(self):
        s = session()
        s.subagents["b"].running = False
        a = alerts.subagents_completed(s, list(s.subagents.values()), 252, CFG)
        self.check(a, "orbit | Subagents completed",
                   "Tasks: Research notification tools; Draft design\nProgress: 2/2 subagents | Elapsed: 4m 12s")

    def test_subagent_without_description(self):
        s = session()
        s.subagents["a"].description = None
        self.assertTrue(alerts.subagents_completed(s, [s.subagents["a"]], 1, CFG).body.startswith("Task: Explore\n"))

    def test_task_completed(self):
        s = session()
        s.subagents["b"].running = False
        self.check(alerts.task_completed(s, 0, 543, CFG), "orbit | Task completed", "Subagents: 2/2 | Elapsed: 9m 03s")
        self.assertTrue(alerts.task_completed(s, 1, 543, CFG).body.endswith("\nBackground: 1 shell running"))
        self.assertTrue(alerts.task_completed(s, 2, 543, CFG).body.endswith("\nBackground: 2 shells running"))
        s.subagents = {}
        self.assertEqual(alerts.task_completed(s, 0, 543, CFG).body, "Elapsed: 9m 03s")

    def test_task_completed_unknown_start(self):
        self.assertEqual(alerts.task_completed(session(task_started=None, subagents={}), 0, 9, CFG).body,
                         "Claude has finished")

    def test_task_failed(self):
        a = alerts.task_failed(session(), "rate_limit", 130, CFG)
        self.check(a, "orbit | Task failed", "Reason: rate_limit | Elapsed: 2m 10s")
        self.assertTrue(a.needs_user)

    def test_needs_user(self):
        for p, event, body in (
                (pending(), "Permission required", "Tool: Bash | Command: npm install"),
                (pending(tool="Task", detail=""), "Permission required", "Tool: Task"),
                (pending("question"), "Input required", "Claude asked a question"),
                (pending("plan"), "Input required", "Plan awaiting approval"),
                (pending("mcp"), "Input required", "An MCP server requested input")):
            a = alerts.needs_user(session(), p, CFG)
            self.check(a, "orbit | " + event, body)
            self.assertEqual((a.needs_user, a.force, a.pending_id), (True, False, "p"))

    def test_still_waiting(self):
        a = alerts.still_waiting(session(), pending(), 300, CFG)
        self.check(a, "orbit | Still waiting", "Permission pending for 5m | Tool: Bash")
        self.assertEqual((a.force, a.pending_id), (True, "p"))
        for kind in ("question", "plan", "mcp"):
            self.assertEqual(alerts.still_waiting(session(), pending(kind), 300, CFG).body, "Input pending for 5m")

    def test_possible_stall(self):
        s = session(last_activity=0.0, running_tools={"1": "Command: npm test"})
        self.check(alerts.possible_stall(s, 600, CFG), "orbit | Possible stall",
                   "No activity for 10m | Running: npm test")
        s.running_tools = {}
        self.assertEqual(alerts.possible_stall(s, 600, CFG).body, "No activity for 10m")

    def test_session_title(self):
        a = alerts.task_completed(session(title="Fix login", subagents={}), 0, 1, CFG)
        self.assertEqual(a.body, "Elapsed: 1s\nSession: Fix login")

    def test_private_mode_hides_details(self):
        s = session(title="SECRET", running_tools={"1": "Command: SECRET"})
        s.subagents["a"].description = "SECRET"
        made = [alerts.subagents_completed(s, [s.subagents["a"]], 1, PRIVATE), alerts.task_completed(s, 0, 1, PRIVATE),
                alerts.needs_user(s, pending(detail="Command: SECRET"), PRIVATE),
                alerts.still_waiting(s, pending(detail="Command: SECRET"), 300, PRIVATE),
                alerts.possible_stall(s, 600, PRIVATE)]
        self.assertNotIn("SECRET", repr(made))
        self.assertEqual(made[2].body, "Tool: Bash")

    def test_tool_detail(self):
        for tool, given, want in (
                ("Bash", {"command": "npm test"}, "Command: npm test"),
                ("Edit", {"file_path": "/a/b.py", "old_string": "x"}, "File: /a/b.py"),
                ("WebFetch", {"url": "https://x.y"}, "URL: https://x.y"),
                ("Other", {"text": "x"}, ""), ("Bash", {"command": 3}, ""), ("Bash", None, "")):
            self.assertEqual(alerts.tool_detail(tool, given), want)

    def test_clean_layout(self):
        self.assertEqual(alerts.clean("a\n\tb\x00\x1b[31m  c\u202e"), "a b [31m c")
        out = alerts.clean("x" * 200)
        self.assertEqual((len(out), out[-1]), (120, "…"))

    def test_clean_masks_secrets(self):
        for text in ("--password hunter2", "--password=hunter2", "TOKEN=hunter2", "export MY_API_KEY='hunter2'",
                     "Authorization: Bearer hunter2", "https://user:hunter2@host/x", "ghp_hunter2hunter2hunter2",
                     "github_pat_hunter2hunter2hunter2", "sk-ant-hunter2hunter2hunter2",
                     "PGPASSWORD=hunter2 psql", 'curl -d \'{"password":"hunter2"}\'', 'PASSWORD="two hunter2"'):
            with self.subTest(text):
                self.assertNotIn("hunter2", alerts.clean(text))
                self.assertIn("***", alerts.clean(text))

    def test_masks_before_shortening(self):
        self.assertNotIn("hunt", alerts.clean("x" * 103 + " TOKEN=hunter2hunter2"))

    def test_ordinary_commands_are_untouched(self):
        for text in ("npm install", "git log --author=me", "pytest -k token_test", "ls ~/keys"):
            self.assertEqual(alerts.clean(text), text)

    def test_project_names_are_exact(self):
        for name in ("sk-learn-experiments", "Visual Basic Projects", "a  b", "In.Corp Pte. Ltd", "Projét 日本",
                     "\u0645\u06cc\u200c\u062e", "token=demo"):
            self.assertEqual(alerts.task_completed(session(project=name), 0, 1, CFG).title, f"{name} | Task completed")
        self.assertEqual(alerts.task_completed(session(project="a\n\x00b\u202ec"), 0, 1, CFG).title,
                         "a b c | Task completed".replace("b c", "bc"))

    def test_ordinary_words_are_not_secrets(self):
        for text in ("Fix basic auth flow", "Explain the bearer token flow", "sk-learn-experiments", "compass=north"):
            self.assertEqual(alerts.clean(text), text)

    def test_more_secret_forms(self):
        for text in ("curl -u me:hunter2 https://x", "curl --user me:hunter2 x", "DB_PASS=hunter2 ./run",
                     "sk_live_hunter2hunter2hunter2", "Authorization: Basic hunter2", "Bearer hunter2hunter2hunter2"):
            with self.subTest(text):
                self.assertNotIn("hunter2", alerts.clean(text))

    def test_long_commands_are_quick(self):
        import time
        for text in ("a1" * 500_000, "-" * 1_000_000, "://a:" * 200_000, "token" * 200_000, "x " * 500_000):
            start = time.process_time()  # Not clock time: other test files run at the same moment.
            alerts.clean(text)
            self.assertLess(time.process_time() - start, 0.1, text[:5])
