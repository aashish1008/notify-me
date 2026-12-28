"""One background process per session: delivers alerts and runs the timers."""
import json
import os
import time
from datetime import datetime

from . import alerts, events
from .focus import PaneView, herdr_pane, quiet_if_terminal
from .launch import claim, ensure_running, has_work, release  # noqa: F401
from .present import show

SLEEP_GAP = 60  # No single step takes this long, so a longer one means the computer slept.
INTERRUPTED = "[Request interrupted by user"
TAIL = 64 * 1024


def _due(p, now, cfg):
    return cfg.reminder_minutes > 0 and not p.reminded and now - p.since >= cfg.reminder_minutes * 60


def tick(s, now, cfg, view, transcript_mtime):
    """Update the timers and return the alerts to show now."""
    if transcript_mtime and transcript_mtime > s.last_activity:
        s.last_activity, s.stall_alerted = min(transcript_mtime, now), False
    events.collect(s, now, cfg)
    for p in [p for p in s.pending if _due(p, now, cfg)]:
        if view.status in (None, "unknown", "blocked"):
            p.reminded = True
            s.outbox.append(alerts.still_waiting(s, p, now, cfg))
        else:
            s.pending.remove(p)  # herdr shows Claude has moved on, so it was answered.
    if (cfg.stall_minutes > 0 and s.task_started is not None and not s.pending and not s.completing
            and not s.stall_alerted and now - s.last_activity >= cfg.stall_minutes * 60):
        s.stall_alerted = True
        s.outbox.append(alerts.possible_stall(s, now, cfg))
    out, s.outbox = s.outbox, []
    return out


def _shift(s, gap, now):
    """Leave time asleep out of every timer."""
    def move(value):
        return min(value + gap, now)
    s.last_activity = move(s.last_activity)
    if s.task_started is not None:
        s.task_started = move(s.task_started)
    if s.completing:
        s.completing["at"] = move(s.completing["at"])
    for p in s.pending:
        p.since = move(p.since)


def _is_interrupt(line, after):
    if INTERRUPTED.encode() not in line:
        return False
    try:
        entry = json.loads(line)
        content = entry["message"]["content"] if entry["type"] == "user" else ""
        texts = [content] if isinstance(content, str) else [c.get("text", "") for c in content]
        when = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return when > after and any(isinstance(t, str) and t.startswith(INTERRUPTED) for t in texts)


def _read_transcript(s):
    """Look for an interrupt in what was added. Returns when the file last changed."""
    try:
        with open(s.transcript_path, "rb") as f:
            info = os.fstat(f.fileno())
            offset = s.transcript_offset
            if offset is None or offset > info.st_size:
                offset = max(0, info.st_size - TAIL)
            f.seek(offset)
            added = f.read()
    except OSError:
        return None
    whole = added.rfind(b"\n") + 1
    s.transcript_offset = offset + whole
    if any(_is_interrupt(line, s.prompted) for line in added[:whole].splitlines()):
        events.interrupted(s)
    return info.st_mtime


def _claude_gone(pid):
    if not pid:
        return False
    try:
        with open(f"/proc/{pid}/comm") as f:
            return f.read().strip() != "claude"
    except OSError:
        return True


def _deliver(store, session_id, alert, cfg, look, present, log):
    with store.locked(session_id) as s:
        if s.ended or (alert.pending_id and all(p.id != alert.pending_id for p in s.pending)):
            return
        pane = s.herdr_pane
    present(alert, quiet_if_terminal(look(pane), alert.force), cfg.sound, log=log)


def run(store, session_id, cfg, clock=time.time, sleep=time.sleep, look=herdr_pane, present=show,
        log=lambda message: None):
    lock = claim(store, session_id)
    if lock is None:
        return
    asleep = 0

    def step(action, *args, **options):
        """Run one slow step, noting whether the computer slept during it."""
        nonlocal asleep
        before = clock()
        try:
            return action(*args, **options)
        finally:
            spent = clock() - before
            if spent > SLEEP_GAP:
                asleep += spent

    try:
        while True:
            now = clock()
            with store.locked(session_id) as s:
                if asleep:
                    _shift(s, asleep, now)
                    asleep = 0
                changed = _read_transcript(s)
                s.discard = s.ended or _claude_gone(s.claude_pid)
                if s.discard or not has_work(s):
                    # Let go while the session is still locked, so an event saved
                    # next always finds the lock free and starts a new watcher.
                    release(lock)
                    lock = None
                    return
                ask, pane = any(_due(p, now, cfg) for p in s.pending), s.herdr_pane
            view = step(look, pane) if ask else PaneView()
            with store.locked(session_id) as s:
                ready = tick(s, now, cfg, view, changed)
            for alert in ready:
                try:
                    step(_deliver, store, session_id, alert, cfg, look, present, log)
                except Exception as error:  # One bad alert must not stop the rest.
                    log(f"alert not shown: {type(error).__name__}")
            step(sleep, 1)
    finally:
        if lock is not None:
            release(lock)
