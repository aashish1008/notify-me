# notify-me: design

Date: 28/12/2026
Status: reviewed, awaiting owner approval

Items marked **[call]** were chosen by the designer, not requested by the owner.

## Intent

The owner gives Claude Code a job, then moves to something else: another herdr
pane, another Claude session, a website, YouTube. notify-me tells them when
Claude finishes, needs them, or may be stuck, so they neither keep checking
back nor leave Claude waiting. It stays quiet when they are already looking.

## Goals

- Alert when each subagent completes, with progress and elapsed time.
- Alert when the whole task completes or fails.
- Alert when Claude needs a permission, an answer or a plan approval.
- Remind once after 5 minutes if Claude is still waiting on the user.
- Alert once after 10 minutes without activity ("Possible stall").
- Stay quiet when that Claude pane is focused and its terminal is in front.
- Word every alert in a professional, technical style.

## Non-goals

- Predicting time remaining. The owner chose progress and elapsed time instead.
- Phone, email, Slack, Teams or webhook delivery.
- Clicking an alert to jump to the pane.
- Quiet hours, history or a settings screen.
- macOS and native Windows sessions.
- Non-interactive runs (`claude -p`, scripts, SDK). They send no alerts, so a
  script cannot cause a burst of them. **[call]**
- Adding it to orbit's menu. That is separate, later work.
- Anthropic's directory for now: it refuses plugins with hooks from publishers
  that are not Verified.

## Anti-goals

- Slowing down or blocking Claude.
- Alerts so frequent or wrong that the owner turns them off.
- Sending anything off the machine.
- Claiming certainty: a stall alert says "Possible".

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Self-contained plugin (picked)** | Covers every alert inside and outside herdr with no extra app. Alerts may arrive about 4 seconds late |
| B. Build on herdr's alerts | Least work, but only inside herdr and with little control over wording |
| C. Windows tray app | Near-instant and clickable, but far more to build, install and maintain |

The owner picked A.

## Alerts

Titles are `<project> | <event>`, where project is the session's folder name.

| Event | Body |
|---|---|
| Subagent completed | `Task: Research notification tools` / `Progress: 1/2 subagents \| Elapsed: 4m 12s` |
| Task completed | `Subagents: 2/2 \| Elapsed: 9m 03s` |
| Task failed | `Reason: rate_limit \| Elapsed: 2m 10s` |
| Permission required | `Tool: Bash \| Command: npm install` |
| Input required | `Claude asked a question` or `Plan awaiting approval` |
| Still waiting | `Permission pending for 5m \| Tool: Bash` |
| Possible stall | `No activity for 10m \| Running: npm test` |

Rules:

- A **task** starts with a user prompt and ends when "Task completed" or "Task
  failed" is due. A prompt sent while it is still active, including while its
  subagents run, joins the same task. **Elapsed** counts from the task's first
  prompt, and **Progress** counts all its subagents. **[call]**
- Subagent descriptions come from the Agent tool call that launched them. If a
  match is not certain, show the agent type instead; never guess.
- Subagents that finish while an alert is being prepared share one alert that
  names each of them. **[call]**
- "Task completed" is sent only when Claude stops and no subagent, teammate,
  workflow or cloud session is still running. Background shells and monitors do
  not hold it back, because a dev server may never end; the body adds
  `Background: 1 shell running`. The source is the `background_tasks` list that
  Claude Code passes with `Stop`. If the list is missing, use the plugin's own
  subagent count and send the alert: an early "completed" is better than none.
  **[call]**
- Claude Code's own "idle" notification is ignored; it repeats "Task completed".
- Before showing a permission or input alert, check that it is still pending.
- When the session has a title, add `Session: <title>`, so two sessions in one
  project can be told apart. **[call]**
- Sound plays with every alert; alerts that need the user use a different
  Windows sound from completions. **[call]**

## When to stay quiet

Decide at the moment of showing, not when the event happened.

| Situation | Result |
|---|---|
| herdr: this pane is not the visible, focused pane | alert |
| herdr: pane focused, Windows' front window is not a terminal | alert |
| herdr: pane focused and terminal in front | quiet |
| Not in herdr, front window is not a terminal | alert |
| Not in herdr, terminal in front | alert, because the active tab is unknown |
| Any check fails | alert |

"Still waiting" ignores focus: five unanswered minutes on a focused pane
usually means the user left the desk. **[call]**

Known limit: if herdr's pane is focused but another Windows Terminal tab is in
front, the plugin may wrongly stay quiet. Use the window title to separate them
if that proves reliable.

## Timers

- **Still waiting:** starts when Claude begins waiting. Track each pending
  request separately, by agent, tool and input. Only a later event for that
  same request, that agent finishing, a new user prompt or the session ending
  clears it; other subagents' activity must not. Claude Code has no event for "the user answered", so
  approving a command that runs longer than 5 minutes can cause one false
  reminder. Inside herdr, also require herdr to report the pane as blocked.
- **Possible stall:** runs only while a task is active and Claude is not
  waiting on the user. Activity is any hook event from the session or its
  subagents, or growth of the transcript. One alert per quiet period.
- Interrupting Claude or denying a request should stop the timers it affects.
  Claude Code sends no event for a denial, and interrupts are unproven (see
  Verify first). If one cannot be detected, accept at most one false alert and
  document it. **[call]**
- Timers are held by one background watcher per session. It exits when the
  session ends, the Claude process disappears or there is nothing to time.

## Structure

    notify-me/
      .claude-plugin/plugin.json        name, version, settings
      .claude-plugin/marketplace.json   makes the repo its own marketplace
      hooks/hooks.json                  event triggers
      scripts/                          Python helper, watcher, PowerShell text
      tests/
      README.md  CHANGELOG.md  LICENSE (MIT)

- **Hook entry point** (Python 3 standard library only): reads the event,
  updates session state and returns at once. Always exits 0 and never prints a
  decision.
- **Session state:** one locked file per session in `CLAUDE_PLUGIN_DATA`.
- **Presenter:** checks herdr first, then uses one PowerShell launch both to
  check the front window and to show the alert.
- **Linux without Windows:** uses `notify-send`; if missing, logs how to get it.

Events: `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `PostToolUseFailure`,
`PermissionRequest`, `SubagentStart`, `SubagentStop`, `Notification` (MCP input
requests), `Stop`, `StopFailure`, `SessionEnd`.

## Settings

Declared as the plugin's `userConfig`. **[call]**

| Setting | Default |
|---|---|
| `reminder_minutes` (0 = off) | 5 |
| `stall_minutes` (0 = off) | 10 |
| `subagent_alerts` | on |
| `sound` | on |
| `show_details` (commands and descriptions) | on |

`python3 scripts/notify.py --test` shows a sample alert and prints what the
focus check sees, for troubleshooting. **[call]**

## Security and privacy

- No network access, no credentials, no administrator rights.
- Alert text is untrusted. Never splice it into PowerShell or a shell; pass it
  as encoded data and insert it as a text node.
- Do not use `-ExecutionPolicy Bypass` or `-EncodedCommand`. The tested machine
  is `Restricted`; feeding the script on standard input worked there.
- Commands can contain secrets, and Windows keeps alerts in its notification
  centre. Shorten commands to 120 characters, mask common token and password
  patterns, and say in the README that masking is best effort and
  `show_details` turns details off.
- State never holds prompts or replies. Delete it at session end, and clear
  leftovers older than 24 hours. The log is capped and holds no commands.
- The repo contains no personal names, emails, company names or machine paths.

## Failure behaviour

A failure anywhere must leave Claude unaffected. Log it and carry on.
Missing herdr, PowerShell or `notify-send` is an expected case.

## Verify first

Facts not yet proven. Test these before building on them:

1. A detached watcher survives after its hook returns in interactive sessions.
2. `PreToolUse` fires for `AskUserQuestion` and `ExitPlanMode`.
3. herdr's `focused` value is false for a pane in a hidden tab or workspace.
4. What interrupting Claude leaves behind (event, transcript or herdr status).
5. Which app name Windows shows on the alert without registering a new app.
6. How a subagent's launch can be matched to its start event.
7. `background_tasks` lists running subagents when Claude stops.
8. How a hook can recognise a non-interactive run.

If 1 or 2 fails, stop and return to the owner. Others have a fallback above or
become a documented limit.

## Known limits for the README

- Alerts may take about 4 seconds.
- Windows can hide pop-ups while an app is full screen, including full-screen
  video, and when Do Not Disturb is on. They still reach the notification
  centre. The README explains the Windows setting; the plugin never changes it.
- The previous notify plugin should be disabled to avoid double alerts.

## Testing

- Automated tests feed recorded events to the scripts in a temporary home, with
  stand-ins for herdr, PowerShell and `notify-send`, and a controllable clock.
- Cover every alert, every quiet rule, both timers, overlapping subagents,
  hostile alert text, corrupt state and missing tools.
- `claude plugin validate` and the tests run in GitHub Actions.
- Manual checklist on real Windows and WSL: other pane, browser in front,
  full-screen video, two sessions, interrupted task.

## Publishing

- A separate public GitHub repo named `notify-me`, under the owner's personal
  account. Marketplace name: `notify-me-plugins`. **[call]**
- Try it locally with `claude --plugin-dir` first.
- Creating the public repo and pushing each need the owner's explicit yes.
- Follow the directory's packaging rules where practical, so it can be
  submitted later without a rewrite.

## Left to the builder

File split inside `scripts/`, state format, polling interval, log size, exact
Windows sounds and masking patterns.
