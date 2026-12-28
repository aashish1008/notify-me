"""Starting the watcher. Kept small because every hook loads it."""
import fcntl
import os


def has_work(s):
    return bool(s.ended or s.task_started is not None or s.pending or s.outbox or s.finished or s.completing)


def claim(store, session_id):
    """Take the one-watcher lock, or return None if a watcher is running."""
    lock = store.open_lock(session_id, ".watch")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock
    except OSError:
        os.close(lock)
        return None


def release(lock):
    os.close(lock)


def ensure_running(store, session_id, command):
    """Start a watcher if needed. Call only after the event has been saved."""
    lock = claim(store, session_id)
    if lock is None:
        return
    release(lock)
    import subprocess  # Slow to load, and rarely needed by the hook.
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd="/", start_new_session=True)
