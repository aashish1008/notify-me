"""User settings, passed by Claude Code as environment variables."""
import math
import os
from dataclasses import dataclass

PREFIX = "CLAUDE_PLUGIN_OPTION_"


def _number(env, name, default):
    try:
        value = float(env[PREFIX + name])
    except (KeyError, ValueError):
        return default
    return value if math.isfinite(value) and value >= 0 else default


def _switch(env, name):
    return env.get(PREFIX + name, "").strip().lower() not in ("false", "0", "no", "off")


@dataclass
class Settings:
    reminder_minutes: float = 5
    stall_minutes: float = 10
    subagent_alerts: bool = True
    sound: bool = True
    show_details: bool = True

    @classmethod
    def from_env(cls, env=os.environ):
        return cls(
            reminder_minutes=_number(env, "REMINDER_MINUTES", 5),
            stall_minutes=_number(env, "STALL_MINUTES", 10),
            subagent_alerts=_switch(env, "SUBAGENT_ALERTS"),
            sound=_switch(env, "SOUND"),
            show_details=_switch(env, "SHOW_DETAILS"),
        )


def is_interactive(env=os.environ):
    """Scripted runs (claude -p, the SDK) report another value and stay silent."""
    return env.get("CLAUDE_CODE_ENTRYPOINT") == "cli"
