import unittest
from tests.helpers import fixture
from notify_me import events
from notify_me.config import Settings
from notify_me.state import Session

CFG = Settings()
AUTO = "UserPromptSubmit-automatic"


class Run:
    """Feeds events to one session and records the alerts that come out."""

    def __init__(self, cfg=CFG):
        self.s, self.cfg, self.now, self.sent = Session(session_id="s"), cfg, 0.0, []

    def __call__(self, name, at=None, **changes):
        self.now = self.now + 0.1 if at is None else at
        events.apply(self.s, fixture(name, **changes), self.now, self.cfg)
        return self

    def collect(self, at=None):
        self.now = self.now + 3 if at is None else at
        events.collect(self.s, self.now, self.cfg)
        self.sent += self.s.outbox
        self.s.outbox = []
        return self

    def launch(self, use, desc, agent=None, kind="general-purpose"):
        given = {"description": desc, "subagent_type": kind, "prompt": "x"}
        self("PreToolUse-Agent", tool_use_id=use, tool_input=given)
        if agent:
            self("PostToolUse-Agent", tool_use_id=use, tool_input=given,
                 tool_response={"isAsync": True, "agentId": agent, "description": desc})
        return self

    def start(self, agent, kind="general-purpose"):
        return self("SubagentStart", agent_id=agent, agent_type=kind)

    def stop_agent(self, agent, at=None, kind="general-purpose"):
        return self("SubagentStop", at, agent_id=agent, agent_type=kind)

    @property
    def names(self):
        return [a.event for a in self.sent]


def bg(kind="subagent", status="running"):
    return [{"id": "x", "type": kind, "status": status, "description": "d"}]


class EventsTest(unittest.TestCase):
    def two(self, **kw):
        r = Run(**kw)("UserPromptSubmit", 0.0)
        r.launch("t1", "Colours", "a").start("a").launch("t2", "Animals", "b").start("b")
        return r

    def test_two_subagents_then_done(self):
        r = self.two()
        r.stop_agent("a", 60).collect(61).stop_agent("b", 120).collect(121)("Stop", 130, background_tasks=[]).collect(133)
        self.assertEqual(r.names, ["Subagent completed", "Subagent completed", "Task completed"])
        self.assertIn("Task: Colours\nProgress: 1/2 subagents", r.sent[0].body)
        self.assertIn("Task: Animals\nProgress: 2/2 subagents", r.sent[1].body)
        self.assertEqual(r.sent[2].body, "Subagents: 2/2 | Elapsed: 2m 10s")
        self.assertEqual(r.sent[2].title, "orbit | Task completed")

    def test_subagents_finishing_together_share_one_alert(self):
        r = self.two().stop_agent("a").stop_agent("b").collect()
        self.assertEqual(r.names, ["Subagents completed"])
        self.assertIn("Tasks: Colours; Animals", r.sent[0].body)

    def test_stop_waits_for_running_subagent(self):
        for kind in ("subagent", "teammate", "workflow", "cloud session"):
            with self.subTest(kind):
                r = Run()("UserPromptSubmit")("Stop", background_tasks=bg(kind)).collect(500)
                self.assertEqual(r.names, [])
                r(AUTO)("Stop", background_tasks=[]).collect()
                self.assertEqual(r.names, ["Task completed"])

    def test_brief_idle_between_wakeups_is_not_completion(self):
        r = self.two()("Stop", 10, background_tasks=[]).collect(11)(AUTO, 11.5).collect(20)
        self.assertEqual(r.names, [])
        r("Stop", 21, background_tasks=[]).collect(24)
        self.assertEqual(r.names, ["Task completed"])

    def test_running_shell_does_not_hold_completion(self):
        r = Run()("UserPromptSubmit", 0.0)("Stop", 10, background_tasks=bg("shell") + bg("shell", "completed")).collect()
        self.assertEqual(r.sent[0].body, "Elapsed: 10s\nBackground: 1 shell running")

    def test_missing_background_list(self):
        r = Run()("UserPromptSubmit")("Stop", background_tasks=None).collect()
        self.assertEqual(r.names, ["Task completed"])
        r = self.two()("Stop", background_tasks=None).collect()
        self.assertEqual(r.names, [])

    def test_prompt_during_task_joins_it(self):
        r = self.two()("UserPromptSubmit", 50).stop_agent("a", 100).collect(101)
        self.assertIn("1/2 subagents | Elapsed: 1m 41s", r.sent[0].body)

    def test_new_prompt_after_completion_resets_progress(self):
        r = self.two().stop_agent("a").stop_agent("b")("Stop", 50, background_tasks=[]).collect(53)
        r("UserPromptSubmit", 100)("Stop", 110, background_tasks=[]).collect(113)
        self.assertEqual(r.sent[-1].body, "Elapsed: 10s")

    def test_foreground_subagent_matched_when_only_one_fits(self):
        r = Run()("UserPromptSubmit").launch("t1", "Colours").start("a").launch("t2", "Animals").start("b")
        self.assertEqual([a.description for a in r.s.subagents.values()], ["Colours", "Animals"])

    def test_uncertain_match_uses_agent_type(self):
        r = Run()("UserPromptSubmit").launch("t1", "Colours").launch("t2", "Animals").start("a").start("b")
        r.stop_agent("a").stop_agent("b").collect()
        self.assertIn("Tasks: general-purpose; general-purpose", r.sent[0].body)

    def test_late_launch_result_fixes_description(self):
        r = Run()("UserPromptSubmit").launch("t1", "Colours").launch("t2", "Animals").start("a")
        r("PostToolUse-Agent", tool_use_id="t1", tool_response={"agentId": "a", "description": "Colours"})
        self.assertEqual(r.s.subagents["a"].description, "Colours")

    def test_permission_alert_and_answer(self):
        r = Run()("UserPromptSubmit")("PreToolUse")("PermissionRequest").collect()
        self.assertEqual(r.names, ["Permission required"])
        self.assertEqual(r.sent[0].body, "Tool: Bash | Command: date > a.txt")
        self.assertEqual(r.sent[0].pending_id, r.s.pending[0].id)
        r("PostToolUse")
        self.assertEqual((r.s.pending, r.s.running_tools), ([], {}))

    def test_other_agent_activity_keeps_request_pending(self):
        r = self.two()("PermissionRequest")
        r("PostToolUse", agent_id="a").stop_agent("a")(AUTO)("PostToolUse", tool_input={"command": "other"})
        self.assertEqual(len(r.s.pending), 1)

    def test_stopping_clears_only_own_requests(self):
        r = self.two()("PermissionRequest")("PermissionRequest", agent_id="a").stop_agent("a")
        self.assertEqual([p.agent_id for p in r.s.pending], [None])
        r("PermissionRequest", agent_id="b")("Stop", background_tasks=bg())
        self.assertEqual([p.agent_id for p in r.s.pending], ["b"])
        r("UserPromptSubmit")
        self.assertEqual(r.s.pending, [])

    def test_twin_requests_clear_one_at_a_time(self):
        r = Run()("UserPromptSubmit")("PermissionRequest")("PermissionRequest")("PostToolUse")
        self.assertEqual(len(r.s.pending), 1)
        r("PostToolUse", hook_event_name="PostToolUseFailure")
        self.assertEqual(r.s.pending, [])

    def test_question_alerts_once_and_clears_when_answers_change_input(self):
        r = Run()("UserPromptSubmit")("PreToolUse-AskUserQuestion")
        r("PermissionRequest", tool_name="AskUserQuestion").collect()
        self.assertEqual([(a.event, a.body) for a in r.sent], [("Input required", "Claude asked a question")])
        r("PostToolUse-AskUserQuestion", tool_input={"answers": {"x": "y"}})
        self.assertEqual(r.s.pending, [])

    def test_plan(self):
        r = Run()("UserPromptSubmit")("PreToolUse-ExitPlanMode")("PermissionRequest", tool_name="ExitPlanMode").collect()
        self.assertEqual([a.body for a in r.sent], ["Plan awaiting approval"])

    def test_mcp_input(self):
        r = Run()("UserPromptSubmit")("Notification-permission_prompt", notification_type="elicitation_dialog").collect()
        self.assertEqual([a.body for a in r.sent], ["An MCP server requested input"])
        r("Notification-permission_prompt", notification_type="elicitation_response")
        self.assertEqual(r.s.pending, [])

    def test_resumed_subagent_counted_once(self):
        r = self.two().stop_agent("a").collect().start("a")
        self.assertEqual(sum(a.running for a in r.s.subagents.values()), 2)
        r.stop_agent("a").collect()
        self.assertIn("1/2", r.sent[-1].body)

    def test_internal_helper_agents_ignored(self):
        r = Run()("UserPromptSubmit", 0.0)("SubagentStop-internal", 50).collect(60)
        self.assertEqual((r.names, r.s.last_activity), ([], 0.0))

    def test_stop_without_prompt(self):
        r = Run()("Stop", background_tasks=[]).collect()
        self.assertEqual([a.body for a in r.sent], ["Claude has finished"])

    def test_stop_failure(self):
        r = Run()("UserPromptSubmit", 0.0)("Stop", 130, hook_event_name="StopFailure", error="rate_limit").collect()
        self.assertEqual([(a.event, a.body) for a in r.sent], [("Task failed", "Reason: rate_limit | Elapsed: 2m 10s")])
        self.assertIsNone(r.s.task_started)

    def test_subagent_alerts_off(self):
        r = self.two(cfg=Settings(subagent_alerts=False)).stop_agent("a").stop_agent("b")
        r("Stop", background_tasks=[]).collect()
        self.assertEqual(r.names, ["Task completed"])
        self.assertIn("Subagents: 2/2", r.sent[0].body)

    def test_ignored_events(self):
        r = Run()("UserPromptSubmit", 0.0)
        r("Notification-permission_prompt", 50, notification_type="idle_prompt")("Stop", 60, hook_event_name="NewEvent")
        self.assertEqual((r.collect().names, r.s.last_activity), ([], 0.0))
        events.apply(r.s, {}, 1.0, CFG)
        events.apply(r.s, {"hook_event_name": "PreToolUse"}, 1.0, CFG)

    def test_activity_resets_stall(self):
        r = Run()("UserPromptSubmit", 0.0)
        r.s.stall_alerted = True
        r("PreToolUse", 40)
        self.assertEqual((r.s.last_activity, r.s.stall_alerted), (40, False))

    def test_project_name(self):
        for cwd, want in (("/mnt/c/In.Corp Pte. Ltd/Projét 日本 (1)", "Projét 日本 (1)"), ("/a/b/", "b"), ("/", "/")):
            s = Session()
            events.apply(s, fixture("UserPromptSubmit", cwd=cwd), 0.0, CFG)
            events.apply(s, fixture("PreToolUse", cwd="/elsewhere"), 0.0, CFG)
            self.assertEqual(s.project, want)

    def test_no_prompt_or_reply_is_stored(self):
        r = Run()("UserPromptSubmit", prompt="PRIVATE")("Stop", last_assistant_message="PRIVATE", background_tasks=[])
        self.assertNotIn("PRIVATE", repr(r.s))

    def test_interrupt(self):
        r = Run()("UserPromptSubmit")("PreToolUse")("PermissionRequest")
        events.interrupted(r.s)
        self.assertEqual((r.s.pending, r.s.running_tools, r.s.task_started), ([], {}, None))

    def test_interrupt_keeps_background_subagents(self):
        r = self.two()("PermissionRequest", agent_id="a")("PermissionRequest")
        events.interrupted(r.s)
        self.assertEqual([p.agent_id for p in r.s.pending], ["a"])
        self.assertIsNotNone(r.s.task_started)

    def test_interrupt_ends_foreground_subagents(self):
        r = Run()("UserPromptSubmit").launch("t1", "Colours").start("a")("PermissionRequest", agent_id="a")
        events.interrupted(r.s)
        self.assertEqual((r.s.pending, r.s.task_started), ([], None))
        self.assertNotIn("Subagent completed", r.collect().names)

    def test_session_end(self):
        self.assertTrue(Run()("SessionEnd").s.ended)
