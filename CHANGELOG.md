# Changelog

## 0.4.0

- Change-size guard. `speakeasy new --max-files N --max-lines N` (also
  `maxFiles` / `maxLines` in `--stdin-json`, and `max_files` / `max_lines` in
  the MCP `create_task` tool) stops a task whose change grows past the limit:
  the agent is interrupted (Escape), the task is marked *needs you* with
  `Stopped: 22 files / 610 lines changed (limit 15 / 400)`, and you get a
  notification. It trips once.
- The change is measured in the git repository around the task's folder,
  from the commit it started on to the working tree, untracked files
  included, so commits made during the task count too. Outside git the
  guard is off and the task says so.
- `speakeasy set max-files N` / `max-lines N` set defaults for new tasks
  (0 = off, the default). A per-task `--max-files 0` turns one off.
- `speakeasy limit <task>` shows the limits and the change so far;
  `--max-files`, `--max-lines` or `--off` change them and re-arm the guard.
  Then `speakeasy send <task> continue`.
- MCP clients can only tighten your default limits. `list_tasks` and
  `ls --json` include each task's `limits`.
- Agents take an `interruptKeys` setting (tmux key names, default Escape).
- Task events. Every change of state is an event, `{"v": 1, "event", "time",
  "reason", "task": {...}, "git": {"branch", "pr_url"}}`, sent once per
  change: `task.started`, `task.needs_you` (with a `reason`: permission,
  question, idle, trust, sign_in, review, attention), `task.done`,
  `task.exited` (exit code, or `stopped`), `task.stuck` (status unchanged for
  `stuckMinutes` while running, default 20, once until it changes; `set
  stuck-minutes N`), and `task.limit_tripped` (one event; sinks listening for
  `needs_you` get it too).
- Events are logged to `~/.local/state/speakeasy/events.jsonl` (rotated at
  4 MB). `speakeasy events [--since SEQ|ID|TIME] [--follow] [--json] [--task T]`
  reads it; the MCP server has an `events` tool that returns events after a
  cursor.
- Sinks: `speakeasy sink add NAME --command 'PROG ARGS' | --webhook URL`,
  `sink ls`, `sink rm`, `sink test`. A command gets the event JSON on stdin
  (no shell). A webhook is POSTed the event, with 3 retries, signed the
  Standard Webhooks way when given `--secret-env VAR` or `--secret-file
  PATH` (the secret is never stored, printed or logged). `--events`,
  `--agents` and `--include-screen N` (the screen's last lines) filter and
  extend what a sink gets. Delivery runs in a detached process; failures are
  logged as `sink.failed` events.
- `speakeasy new --report-to SINK[,SINK]` (also `reportTo` in
  `--stdin-json` and `report_to` in MCP `create_task`) sends that task's
  events to those sinks as well as the `--default` ones, so whoever started a
  task hears back. `create_task` returns an events `cursor`; `list_tasks` and
  `ls --json` include `reportTo`.

## 0.3.3

- Claude Code tasks report their status even when your own Claude settings
  have `"disableAllHooks": true`. That setting also silenced the hooks
  Speakeasy passes with `--settings`, so the bar never saw a task working,
  waiting or done. Speakeasy now passes `"disableAllHooks": false` for its own
  sessions; hooks in your own settings run in those sessions too. Found by
  Exori on X.
- A config.json that isn't valid JSON (or isn't an object) now prints a
  warning naming the file and the error, then runs with the defaults.
  `set` and `agents --hide/--show` refuse to write over it instead of
  replacing it with an empty config.
- `new -i` without a terminal says it needs one instead of a traceback.
- `--help` no longer lists the internal `hook`, `_run` and `_notify` commands.
- `send` right after `new` waits until the first prompt has been typed and
  submitted, so the two no longer run together. A question on screen (a
  trust dialog) is still answered at once.

## 0.3.2

- Task titles no longer appear in any process's arguments. The title shown
  in a task's tmux status line was set with `tmux set-option @se_title <title>`
  on start and on rename; it now goes to `tmux source-file -` on stdin,
  quoted for tmux so `#`, `;`, quotes, `$`, a leading `-` and newlines stay
  text.
- Notifications are sent over D-Bus from inside Python (PyGObject), so the
  task's title and the agent's message are in no process's arguments. When
  PyGObject is missing, the `gdbus` and `notify-send` fallbacks show only a
  generic title ("A Speakeasy task needs you").
- `speakeasy rename <task> -` reads the new title from stdin.
- README: the privacy section lists the remaining, documented exceptions
  (custom agents set to take the prompt as an argument, Codex's own `notify`
  hook, and text typed on Speakeasy's own command line).

Earlier versions: see the git history.
