"""A small capped log. Never write commands, prompts or alert text to it."""
import time
from pathlib import Path

LIMIT = 256 * 1024


def logger(data_dir):
    path = Path(data_dir) / "notify-me.log"

    def write(message):
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if path.exists() and path.stat().st_size > LIMIT - 1024:
                path.write_bytes(path.read_bytes()[-LIMIT // 2:])
            with path.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%d/%m/%Y %H:%M:%S')} {message[:500]}\n")
        except OSError:
            pass
    return write
