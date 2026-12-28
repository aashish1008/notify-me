"""Shared test helpers. Nothing here touches the real home or shows an alert."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def fixture(name, **changes):
    event = json.loads((ROOT / "tests" / "fixtures" / f"{name}.json").read_text())
    event.update(changes)
    return event
