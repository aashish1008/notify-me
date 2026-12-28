"""Is the user already looking at this Claude pane? None means unknown."""
import json
import subprocess
from dataclasses import dataclass


@dataclass
class PaneView:
    focused: "bool | None" = None
    status: "str | None" = None


def herdr_pane(pane_id, run=subprocess.run):
    if not pane_id:
        return PaneView()
    try:
        reply = run(["herdr", "pane", "get", pane_id], capture_output=True, text=True, timeout=2)
        pane = json.loads(reply.stdout)["result"]["pane"]
        focused, status = pane.get("focused"), pane.get("agent_status")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return PaneView()
    return PaneView(focused if isinstance(focused, bool) else None, status if isinstance(status, str) else None)


def quiet_if_terminal(view, force):
    """Stay quiet if a terminal is in front? Only when herdr says this pane is focused."""
    return view.focused is True and not force
