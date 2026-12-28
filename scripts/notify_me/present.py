"""Shows one alert on Windows (from WSL) or on a Linux desktop."""
import base64
import html
import json
import os
import shutil
import subprocess
from pathlib import Path

TOAST = Path(__file__).with_name("toast.ps1")
WINDOWS_FOLDER = "/mnt/c"  # A Windows folder avoids a warning about \\wsl$ paths.


def _run(cmd, run, log, **options):
    try:
        return run(cmd, capture_output=True, encoding="utf-8", errors="replace", **options)
    except (OSError, subprocess.SubprocessError) as error:
        log(f"alert not shown: {type(error).__name__}")
        return None


def _windows(powershell, alert, quiet, sound, run, log, test):
    data = {"title": alert.title, "body": alert.body, "check": quiet, "sound": sound, "needsUser": alert.needs_user}
    if test:
        data["test"] = True
    # Base64 has no quotes, so alert text can never become part of the script.
    payload = base64.b64encode(json.dumps(data).encode()).decode()
    reply = _run([powershell, "-NoProfile", "-NonInteractive", "-Command", "-"], run, log, timeout=20,
                 input=f"$payload = '{payload}'\n{TOAST.read_text(encoding='utf-8')}\n",
                 cwd=WINDOWS_FOLDER if os.path.isdir(WINDOWS_FOLDER) else None)
    words = reply.stdout.split() if reply else []
    if words and words[-1] in ("shown", "quiet"):
        return " ".join(words[-1:] + words[:-1])
    log("alert not shown: PowerShell reported no result")
    return "failed"


def _linux(notify_send, alert, run, log):
    urgency = "critical" if alert.needs_user else "normal"
    reply = _run([notify_send, "--app-name=notify-me", f"--urgency={urgency}", "--",
                  alert.title, html.escape(alert.body, quote=False)], run, log, timeout=10)
    return "shown" if reply and reply.returncode == 0 else "failed"


def show(alert, quiet_if_terminal, sound, run=subprocess.run, which=shutil.which, log=lambda message: None,
         test=False):
    """Returns shown, quiet or failed. A test also names the front window."""
    powershell = which("powershell.exe")
    if powershell:
        return _windows(powershell, alert, quiet_if_terminal, sound, run, log, test)
    notify_send = which("notify-send")
    if notify_send:
        return _linux(notify_send, alert, run, log)
    log("notify-send is missing. Install it with: sudo apt install libnotify-bin")
    return "failed"
