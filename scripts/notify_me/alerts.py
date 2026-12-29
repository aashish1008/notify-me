"""All alert wording. Text from Claude is untrusted, so it goes through clean()."""
import re

from .state import Alert

LIMIT = 120
SCANNED = 2000  # Hooks must stay fast, however long a command is.
DIRECTION = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"  # Can make text read backwards.
_SECRET_NAME = r"(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)"
_VALUE = r"(?:\"[^\"]*\"|'[^']*'|[^\s\"',;&|}]+)"
_MASKS = (
    (re.compile(r"(://[^\s:/@]{0,100}:)[^\s@]+@"), r"\1***@"),
    (re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic)\s+)[^\s\"']+"), r"\1***"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w+/=.~-]{16,}"), r"\1 ***"),
    (re.compile(r"\b(?:gh[a-z]_|github_pat_|sk_live_|sk_test_|xox[a-z]-|glpat-|AKIA)[\w-]{8,}"), "***"),
    (re.compile(r"\bsk-(?=[\w-]{0,80}\d)[\w-]{16,}"), "***"),
    (re.compile(r"((?:^|\s)(?:-u|--user)[\s=]+[^\s:]{1,100}:)\S+"), r"\1***"),
    (re.compile(r"(?i)(?<!-)(-[\w-]{0,41}" + _SECRET_NAME + r")(\s+)" + _VALUE), r"\1\2***"),
    (re.compile(r"(?i)(" + _SECRET_NAME + r"[\"']?\s*[=:]\s*)" + _VALUE), r"\1***"),
    (re.compile(r"(?i)(\b(?:\w{1,40}_)?pass=)" + _VALUE), r"\1***"),
)


def _shorten(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def clean(text, limit=LIMIT):
    """One printable line, with likely secrets masked, then shortened."""
    text = str(text)[:SCANNED]
    text = "".join(c if c.isprintable() else " " if c.isspace() or ord(c) < 32 else "" for c in text)
    text = " ".join(text.split())
    for pattern, replacement in _MASKS:
        text = pattern.sub(replacement, text)
    return _shorten(text, limit)


def folder_name(text):
    """A folder name exactly as it is, minus characters that could disrupt the alert."""
    text = "".join(" " if c in "\n\t" else c for c in str(text)[:SCANNED]
                   if c in "\n\t" or (c not in DIRECTION and ord(c) >= 32 and not 127 <= ord(c) < 160))
    return _shorten(text, LIMIT)


def elapsed(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds:02d}s"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def tool_detail(tool, tool_input):
    if not isinstance(tool_input, dict):
        return ""
    for key, label in (("command", "Command"), ("file_path", "File"), ("url", "URL")):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return f"{label}: {clean(value)}"
    return ""


def _alert(s, event, lines, cfg, **flags):
    if s.title and cfg.show_details:
        lines = lines + [f"Session: {clean(s.title)}"]
    title = f"{folder_name(s.project) or 'Claude Code'} | {event}"
    return Alert(event=event, title=title, body="\n".join(lines), **flags)


def _took(s, now):
    return [f"Elapsed: {elapsed(now - s.task_started)}"] if s.task_started is not None else []


def _progress(s):
    return f"{sum(not a.running for a in s.subagents.values())}/{len(s.subagents)}"


def subagents_completed(s, done, now, cfg):
    names = "; ".join(clean((cfg.show_details and a.description) or a.agent_type or "subagent") for a in done)
    many = len(done) > 1
    return _alert(s, "Subagents completed" if many else "Subagent completed",
                  [f"{'Tasks' if many else 'Task'}: {names}",
                   " | ".join([f"Progress: {_progress(s)} subagents"] + _took(s, now))],
                  cfg, needs_user=False)


def task_completed(s, shells, now, cfg):
    facts = ([f"Subagents: {_progress(s)}"] if s.subagents else []) + _took(s, now)
    lines = [" | ".join(facts) or "Claude has finished"]
    if shells:
        lines.append(f"Background: {shells} shell{'s' if shells > 1 else ''} running")
    return _alert(s, "Task completed", lines, cfg, needs_user=False)


def task_failed(s, reason, now, cfg):
    return _alert(s, "Task failed", [" | ".join([f"Reason: {clean(reason)}"] + _took(s, now))], cfg, needs_user=True)


def needs_user(s, p, cfg):
    if p.kind == "permission":
        event = "Permission required"
        line = f"Tool: {clean(p.tool)}" + (f" | {p.detail}" if p.detail and cfg.show_details else "")
    else:
        event = "Input required"
        line = {"question": "Claude asked a question", "plan": "Plan awaiting approval",
                "mcp": "An MCP server requested input"}[p.kind]
    return _alert(s, event, [line], cfg, needs_user=True, pending_id=p.id)


def _minutes(seconds):
    return f"{int(seconds // 60)}m"


def still_waiting(s, p, now, cfg):
    waited = _minutes(now - p.since)
    line = (f"Permission pending for {waited} | Tool: {clean(p.tool)}" if p.kind == "permission"
            else f"Input pending for {waited}")
    return _alert(s, "Still waiting", [line], cfg, needs_user=True, force=True, pending_id=p.id)


def possible_stall(s, now, cfg):
    line = f"No activity for {_minutes(now - s.last_activity)}"
    if s.running_tools and cfg.show_details:
        line += " | Running: " + list(s.running_tools.values())[-1].split(": ", 1)[-1]
    return _alert(s, "Possible stall", [line], cfg, needs_user=True)
