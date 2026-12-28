"""Turns Claude Code events into session changes and queued alerts."""
import hashlib
import json
import os

from . import alerts
from .state import Pending, Subagent

SETTLE_SECONDS = 2  # Claude can look idle for a moment between two wake-ups.
HOLDS_COMPLETION = ("subagent", "teammate", "workflow", "cloud session")
INPUT_TOOLS = {"AskUserQuestion": "question", "ExitPlanMode": "plan"}
AUTOMATIC_PROMPT = "<task-notification>"  # Background work waking Claude, not the user.


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _tool_key(event):
    return f"{event.get('agent_id') or ''}/{event.get('tool_use_id') or ''}"


def _project(cwd):
    return os.path.basename(cwd.rstrip("/")) or "/"


def _wait_for_user(s, event, kind, now, cfg):
    tool, given = event.get("tool_name") or "", event.get("tool_input")
    p = Pending(id=os.urandom(8).hex(), kind=kind, agent_id=event.get("agent_id"), tool=tool,
                input_hash=_hash(given), detail=alerts.tool_detail(tool, given), since=now)
    s.pending.append(p)
    s.outbox.append(alerts.needs_user(s, p, cfg))


def _forget_agent(s, agent_id):
    s.pending = [p for p in s.pending if p.agent_id != agent_id]
    prefix = f"{agent_id or ''}/"
    s.running_tools = {k: v for k, v in s.running_tools.items() if not k.startswith(prefix)}


def _end_task(s):
    s.task_started = s.completing = None
    s.running_tools, s.launches = {}, []


def _prompt(s, event, now, cfg):
    s.completing, s.ended, s.prompted = None, False, now
    if not str(event.get("prompt", "")).startswith(AUTOMATIC_PROMPT):
        s.pending = []
    if s.task_started is None:
        s.task_started = now
        s.subagents, s.finished, s.launches, s.running_tools = {}, [], [], {}


def _tool_starts(s, event, now, cfg):
    s.completing = None
    tool, given = event.get("tool_name") or "", event.get("tool_input")
    s.running_tools[_tool_key(event)] = alerts.tool_detail(tool, given) or f"Tool: {alerts.clean(tool)}"
    if tool in INPUT_TOOLS:
        _wait_for_user(s, event, INPUT_TOOLS[tool], now, cfg)
    elif tool == "Agent" and isinstance(given, dict):
        s.launches.append({"use": event.get("tool_use_id"), "agent_id": None,
                           "type": given.get("subagent_type") or "general-purpose",
                           "description": alerts.clean(given.get("description") or "")})


def _permission(s, event, now, cfg):
    s.completing = None
    if event.get("tool_name") not in INPUT_TOOLS:
        _wait_for_user(s, event, "permission", now, cfg)


def _tool_ends(s, event, now, cfg):
    s.running_tools.pop(_tool_key(event), None)
    tool, agent, given = event.get("tool_name") or "", event.get("agent_id"), _hash(event.get("tool_input"))
    for p in s.pending:
        # Answers can change a question's input, so those match on the tool alone.
        if (p.agent_id, p.tool) == (agent, tool) and (p.input_hash == given or tool in INPUT_TOOLS):
            s.pending.remove(p)
            break
    if tool == "Agent":
        _launch_result(s, event)


def _launch_result(s, event):
    launch = next((x for x in s.launches if x["use"] == event.get("tool_use_id")), None)
    result = event.get("tool_response")
    agent_id = result.get("agentId") if isinstance(result, dict) else None
    description = launch["description"] if launch else None
    if agent_id in s.subagents:
        s.subagents[agent_id].description = description or s.subagents[agent_id].description
        s.subagents[agent_id].background = bool(result.get("isAsync"))
    elif launch and agent_id and result.get("isAsync"):
        launch["agent_id"] = agent_id  # The start event is still to come.
        return
    if launch:
        s.launches.remove(launch)


def _agent_starts(s, event, now, cfg):
    s.completing = None
    agent_id, kind = event.get("agent_id") or "", event.get("agent_type") or ""
    if agent_id in s.subagents:  # Resumed: the same subagent, counted once.
        s.subagents[agent_id].running = True
        s.finished = [a for a in s.finished if a != agent_id]
        return
    exact = [x for x in s.launches if x["agent_id"] == agent_id]
    fits = exact or [x for x in s.launches if x["agent_id"] is None and x["type"] == kind]
    launch = fits[0] if len(fits) == 1 else None
    s.subagents[agent_id] = Subagent(agent_id, kind, launch["description"] if launch else None, True, now,
                                     background=bool(exact))
    if exact:
        s.launches.remove(launch)
    elif launch:
        launch["type"] = None  # Taken, but its result may still arrive.


def _agent_stops(s, event, now, cfg):
    agent = s.subagents[event["agent_id"]]
    _forget_agent(s, agent.agent_id)
    if agent.running:
        agent.running = False
        if cfg.subagent_alerts:
            s.finished.append(agent.agent_id)


def _notification(s, event, now, cfg):
    if event["notification_type"] in ("elicitation_dialog", "elicitation_url_dialog"):
        s.completing = None
        _wait_for_user(s, event, "mcp", now, cfg)
    else:
        s.pending = [p for p in s.pending if p.kind != "mcp"]


def _stop(s, event, now, cfg):
    _forget_agent(s, None)
    tasks = event.get("background_tasks")
    if isinstance(tasks, list):
        running = [t.get("type") for t in tasks if isinstance(t, dict) and t.get("status") == "running"]
    else:
        running = ["subagent" for a in s.subagents.values() if a.running]
    held = any(kind in HOLDS_COMPLETION for kind in running)
    s.completing = None if held else {"at": now, "shells": running.count("shell")}


def _stop_failure(s, event, now, cfg):
    _forget_agent(s, None)
    s.outbox.append(alerts.task_failed(s, event.get("error") or "unknown", now, cfg))
    _end_task(s)


def _session_end(s, event, now, cfg):
    s.ended = True


HANDLERS = {
    "UserPromptSubmit": _prompt, "PreToolUse": _tool_starts, "PermissionRequest": _permission,
    "PostToolUse": _tool_ends, "PostToolUseFailure": _tool_ends, "SubagentStart": _agent_starts,
    "SubagentStop": _agent_stops, "Notification": _notification, "Stop": _stop,
    "StopFailure": _stop_failure, "SessionEnd": _session_end,
}


def _relevant(s, name, event):
    if name == "SubagentStop":  # Claude Code's own helper agents never announce a start.
        return event.get("agent_id") in s.subagents
    if name == "Notification":
        return str(event.get("notification_type")).startswith("elicitation_")
    return name in HANDLERS


def apply(s, event, now, cfg):
    if not s.project and event.get("cwd"):
        s.project = _project(event["cwd"])
    s.title = event.get("session_title") or s.title
    s.transcript_path = event.get("transcript_path") or s.transcript_path
    name = event.get("hook_event_name")
    if not _relevant(s, name, event):
        return
    s.last_activity, s.stall_alerted = now, False
    s.prompted = s.prompted or now  # Enabled mid-session: ignore older interrupts.
    HANDLERS[name](s, event, now, cfg)


def collect(s, now, cfg):
    """Queue what is due: finished subagents together, then a settled completion."""
    done = [s.subagents[a] for a in s.finished if a in s.subagents]
    s.finished = []
    if done:
        s.outbox.append(alerts.subagents_completed(s, done, now, cfg))
    if s.completing and now - s.completing["at"] >= SETTLE_SECONDS:
        s.outbox.append(alerts.task_completed(s, s.completing["shells"], s.completing["at"], cfg))
        _end_task(s)


def interrupted(s):
    """The user pressed Esc or denied a request. Background subagents carry on."""
    s.completing = None
    _forget_agent(s, None)
    for agent in [a for a in s.subagents.values() if a.running and not a.background]:
        _forget_agent(s, agent.agent_id)
        del s.subagents[agent.agent_id]
    if not any(a.running for a in s.subagents.values()):
        _end_task(s)
