"""What notify-me remembers about each Claude session, in one locked file."""
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

LEFTOVER_SECONDS = 24 * 3600


@dataclass
class Alert:
    event: str
    title: str
    body: str
    needs_user: bool
    force: bool = False
    pending_id: "str | None" = None


@dataclass
class Subagent:
    agent_id: str
    agent_type: str
    description: "str | None"
    running: bool
    started: float
    background: bool = False


@dataclass
class Pending:
    id: str
    kind: str  # permission, question, plan or mcp
    agent_id: "str | None"
    tool: str
    input_hash: str
    detail: str
    since: float
    reminded: bool = False


@dataclass
class Session:
    session_id: str = ""
    project: str = ""
    title: str = ""
    transcript_path: str = ""
    herdr_pane: "str | None" = None
    claude_pid: "int | None" = None
    task_started: "float | None" = None
    last_activity: float = 0.0
    running_tools: dict = field(default_factory=dict)
    launches: list = field(default_factory=list)
    subagents: dict = field(default_factory=dict)
    finished: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    outbox: list = field(default_factory=list)
    completing: "dict | None" = None
    stall_alerted: bool = False
    ended: bool = False
    transcript_offset: "int | None" = None
    prompted: float = 0.0

    discard = False  # Not saved: set it to delete the session instead of saving it.


def _encode(session):
    return json.dumps(asdict(session))


def _decode(session_id, text):
    data = json.loads(text)
    data["subagents"] = {k: Subagent(**v) for k, v in data["subagents"].items()}
    data["pending"] = [Pending(**v) for v in data["pending"]]
    data["outbox"] = [Alert(**v) for v in data["outbox"]]
    data["session_id"] = session_id
    return Session(**data)


class SessionStore:
    def __init__(self, data_dir):
        self.dir = Path(data_dir) / "sessions"

    def path(self, session_id, suffix=".json"):
        name = hashlib.sha256(session_id.encode("utf-8", "replace")).hexdigest()[:32]
        return self.dir / (name + suffix)

    def open_lock(self, session_id, suffix):
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        return os.open(self.path(session_id, suffix), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)

    @contextmanager
    def locked(self, session_id):
        """Yield the session while holding its lock, then save it."""
        lock = self.open_lock(session_id, ".lock")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            session = self._load(session_id)
            before = _encode(session) if self.path(session_id).exists() else None
            yield session
            if session.discard:
                self.delete(session_id)
            elif _encode(session) != before:
                self._save(session_id, session)
        finally:
            os.close(lock)

    def _load(self, session_id):
        try:
            return _decode(session_id, self.path(session_id).read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return Session(session_id=session_id)

    def _save(self, session_id, session):
        temp = self.path(session_id, ".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(_encode(session))
        os.replace(temp, self.path(session_id))

    def delete(self, session_id):
        # The lock files stay until the sweep: removing one in use would let two
        # processes hold "the" lock at once.
        self.path(session_id).unlink(missing_ok=True)

    def sweep(self, now):
        """Remove leftovers from sessions that ended without telling us."""
        newest = {}
        for path in self.dir.glob("*"):
            try:
                newest[path.stem] = max(newest.get(path.stem, 0), path.stat().st_mtime)
            except OSError:
                pass
        for stem, touched in newest.items():
            if now - touched > LEFTOVER_SECONDS:
                for path in self.dir.glob(stem + ".*"):
                    path.unlink(missing_ok=True)
