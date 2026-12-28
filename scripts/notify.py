#!/usr/bin/env python3
"""notify-me entry point.

notify.py hook              record one Claude Code event (JSON on standard input)
notify.py watch SESSION_ID  deliver alerts for one session (started by the hook)
notify.py --test            show a sample alert and explain what was detected
"""
import json
import os
import sys
import time
from pathlib import Path

from notify_me import config, events, launch
from notify_me.log import logger
from notify_me.state import Alert, SessionStore


def data_dir():
    return Path(os.environ.get("CLAUDE_PLUGIN_DATA") or Path.home() / ".claude/plugins/data/notify-me")


def claude_pid():
    """The nearest parent process named claude, or None."""
    pid = os.getppid()
    for _ in range(10):
        try:
            with open(f"/proc/{pid}/stat") as f:
                name, rest = f.read().split("(", 1)[1].rsplit(")", 1)
        except (OSError, ValueError, IndexError):
            return None
        if name == "claude":
            return pid
        pid = int(rest.split()[1])
        if pid <= 1:
            return None
    return None


def hook():
    if not config.is_interactive():
        return
    event = json.load(sys.stdin)
    session_id = event.get("session_id") if isinstance(event, dict) else None
    if not isinstance(session_id, str) or not session_id:
        return
    store = SessionStore(data_dir())
    with store.locked(session_id) as s:
        s.herdr_pane = os.environ.get("HERDR_PANE_ID")
        s.claude_pid = s.claude_pid if event.get("hook_event_name") != "UserPromptSubmit" else claude_pid()
        events.apply(s, event, time.time(), config.Settings.from_env())
        work = launch.has_work(s)
    if work:
        launch.ensure_running(store, session_id, [sys.executable, os.path.abspath(__file__), "watch", session_id])


def watch(session_id, log):
    from notify_me import watcher
    store = SessionStore(data_dir())
    store.sweep(time.time())
    watcher.run(store, session_id, config.Settings.from_env(), log=log)


def sample():
    from notify_me import focus, present
    view = focus.herdr_pane(os.environ.get("HERDR_PANE_ID"))
    print(f"herdr pane focused: {view.focused if view.focused is not None else 'unknown (not in herdr?)'}")
    alert = Alert("Test", "notify-me | Test alert", "Alerts are working", needs_user=False)
    result = present.show(alert, False, config.Settings.from_env().sound, test=True, log=print)
    print(f"result: {result}")
    return 0 if result.startswith("shown") else 1


def main(args):
    if args == ["--test"]:
        return sample()
    log = logger(data_dir())
    try:
        if args == ["hook"]:
            hook()
        elif len(args) == 2 and args[0] == "watch":
            watch(args[1], log)
        else:
            print(__doc__)
    except Exception as error:  # Claude must never be affected by a fault here.
        if not isinstance(error, json.JSONDecodeError):
            trace = error.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            log(f"{type(error).__name__} in {os.path.basename(trace.tb_frame.f_code.co_filename)}:{trace.tb_lineno}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
