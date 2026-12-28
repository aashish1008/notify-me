# notify-me

Desktop alerts for Claude Code. notify-me tells you when Claude finishes, needs
you or may be stuck, and stays quiet while you are already watching. Built for
WSL 2 on Windows, with extra support for [herdr](https://herdr.dev). It also
works on Linux desktops.

## Alerts

| Alert | When | Example |
|---|---|---|
| Subagent completed | Each subagent finishes | `Task: Research tools`, `Progress: 1/2 subagents \| Elapsed: 4m 12s` |
| Task completed | All the work is done | `Subagents: 2/2 \| Elapsed: 9m 03s` |
| Task failed | Claude stopped on an error | `Reason: rate_limit \| Elapsed: 2m 10s` |
| Permission required | Claude needs approval | `Tool: Bash \| Command: npm install` |
| Input required | Claude asked a question or finished a plan | `Plan awaiting approval` |
| Still waiting | You have not answered for 5 minutes | `Permission pending for 5m \| Tool: Bash` |
| Possible stall | Nothing has happened for 10 minutes | `No activity for 10m \| Running: npm test` |

Each title starts with the project folder, so you can tell sessions apart.

## Install

You need Claude Code and Python 3.10 or later. On a Linux desktop without
Windows, also run `sudo apt install libnotify-bin`.

```bash
claude plugin marketplace add YOUR_GITHUB_USERNAME/notify-me
claude plugin install notify-me@notify-me-plugins
```

Restart Claude Code. If you use another notification plugin, disable it to
avoid double alerts.

## When it stays quiet

| Where you are | Result |
|---|---|
| In herdr, looking at that Claude pane | Quiet |
| In herdr, in another pane, tab or workspace | Alert |
| In a browser or any other app | Alert |
| Not using herdr | Always alerts, because the active terminal tab is unknown |
| Linux desktop without Windows | Always alerts, because the front window is unknown |

The 5-minute reminder always appears, because you have probably left your desk.

## Settings

Type `/plugin configure notify-me@notify-me-plugins` in Claude Code.

| Setting | Default | What it does |
|---|---|---|
| `reminder_minutes` | 5 | Minutes before the "Still waiting" reminder. 0 turns it off |
| `stall_minutes` | 10 | Minutes before "Possible stall". 0 turns it off |
| `subagent_alerts` | on | Alert for each subagent |
| `sound` | on | Play a sound |
| `show_details` | on | Show commands, file names, descriptions and session titles |

## Update and uninstall

```bash
claude plugin marketplace update notify-me-plugins
claude plugin update notify-me@notify-me-plugins
```

```bash
claude plugin uninstall notify-me@notify-me-plugins
claude plugin marketplace remove notify-me-plugins
```

## Troubleshooting

Show a test alert and see what was detected:

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/notify-me.git
python3 notify-me/scripts/notify.py --test
```

| Problem | Fix |
|---|---|
| `result: shown`, but you see nothing | Turn off Do Not Disturb, and allow notifications from Windows PowerShell in **Settings > System > Notifications** |
| Nothing appears during full-screen video or games | In **Settings > System > Notifications**, expand **Turn on do not disturb automatically** and clear the full-screen option. Until then, alerts wait in the notification centre |
| Alerts are labelled "Windows PowerShell" | Expected. notify-me uses that identity so it does not have to register an app |
| Two alerts for everything | Disable your other notification plugin |
| No alerts at all | Restart Claude Code, then check `~/.claude/plugins/data/notify-me-notify-me-plugins/notify-me.log` |

## Known limits

- Alerts take about 4 seconds to appear on Windows.
- If you approve a command that runs longer than 5 minutes, you may get one
  false reminder. herdr usually prevents this.
- "Possible stall" cannot tell a hung command from a slow one.
- Denying a request may occasionally cause one false reminder, mostly outside
  herdr or when a background subagent asked.
- If another plugin makes Claude carry on after it stops, you may see "Task
  completed" twice.
- Only Claude Code in a terminal sends alerts, not its IDE extensions.
- In herdr, if you switch to another tab of the same Windows Terminal window,
  notify-me may wrongly stay quiet.
- Scripted runs such as `claude -p` send no alerts.
- macOS and Claude Code running directly on Windows are not supported.

## Privacy and security

- **Nothing leaves your computer.** notify-me makes no network connections and
  needs no account, password or administrator rights.
- **What runs:** a short Python script on Claude Code events, one small
  background process per active session, `herdr pane get`, and Windows
  PowerShell or `notify-send` to show the alert. It also reads the end of the
  session transcript, only to notice when you interrupt Claude.
- **What is stored:** project name, session title, subagent descriptions and
  shortened commands, in private files under `~/.claude/plugins/data/`. They
  are deleted when the session ends, or after 24 hours. Your prompts and
  Claude's replies are never stored.
- **Secrets:** likely passwords and tokens in commands are masked, but masking
  is best effort. Alerts can be seen on a shared screen and stay in the
  notification centre. Turn off `show_details` to hide commands completely.

## Development

```bash
tests/run.sh
claude --plugin-dir .
```

Tests use temporary folders and never show a real alert. See
[docs/manual-checklist.md](docs/manual-checklist.md) for the checks that need a
real Windows desktop.

## License

MIT. See [LICENSE](LICENSE).
