# Verified behaviour

Tested on 28/12/2026 with Claude Code 2.1.358, herdr 0.9.5, WSL 2 and Windows PowerShell 5.1.

| # | Check | Result | Decision |
|---|---|---|---|
| 1 | Detached process survives its hook | Yes, it ran for the whole session | Use one detached watcher per session |
| 2 | Questions and plan approvals are visible | Yes. Both fire `PreToolUse`, then `PermissionRequest` | Use `PreToolUse`; ignore the duplicate |
| 3 | herdr `focused` | True for one pane only, across all workspaces | Use it as is |
| 4 | Interrupt or denial | No event. The transcript gains a `user` entry starting `[Request interrupted by user`, and herdr reports `done` | Watch the transcript for that entry |
| 5 | Alert without registering an app | PowerShell accepts it under the Windows PowerShell identity, in about 4 seconds | Use that identity |
| 6 | Matching a subagent to its description | `PostToolUse` for `Agent` returns `agentId` and `description` | Exact match for background subagents. Otherwise match by type only when there is one candidate |
| 7 | `background_tasks` on `Stop` | Lists `type`, `status` (`running`) and `description` | Use it |
| 8 | Non-interactive runs | `CLAUDE_CODE_ENTRYPOINT` is `sdk-cli`; interactive is `cli` | Alert only for `cli` |

## Surprises that change the rules

- Finished background work wakes Claude with an automatic `UserPromptSubmit`
  whose prompt starts `<task-notification>`. It is not the user answering.
- Between two such wake-ups, `Stop` can briefly report nothing running. Wait
  2 seconds before announcing completion, and cancel if Claude resumes.
- `background_tasks` can still list a subagent that has just stopped.
- Internal helper agents send `SubagentStop` with an empty type and no
  `SubagentStart`. Ignore them.
- Settings reach hooks as `CLAUDE_PLUGIN_OPTION_REMINDER_MINUTES`, in capitals,
  and only when set. The code must hold the defaults.
- Claude's process is an ancestor of the hook, named `claude`.

## Not tested

- Telling herdr's Windows Terminal tab from another tab in the same window.
  This remains a known limit.
