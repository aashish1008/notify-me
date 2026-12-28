# Manual checklist

Run `claude --plugin-dir ~/notify-me` on real Windows and WSL before a release.

- [ ] Looking at the pane: quiet
- [ ] Another herdr pane, tab and workspace: alert
- [ ] Browser in front: alert
- [ ] Full-screen video: alert, or found in the notification centre
- [ ] Permission, question and plan: one alert each
- [ ] Permission left for 5 minutes: one reminder
- [ ] `sleep 660` in the foreground with a long timeout: one "Possible stall"
- [ ] Two subagents: progress 1/2, then 2/2, then "Task completed"
- [ ] Two sessions in one project: titles tell them apart
- [ ] Esc during a task, and a denied command: no false alerts afterwards
