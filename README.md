# Speakeasy

**The back room for your AI agents.** Hand Claude Code, Codex, Gemini or
another coding agent a task, give it a name, and it works in a terminal you
never have to look at. The Omarchy bar tells you which tasks are working,
which are done and which need you. A notification taps you on the shoulder
when one wants an approval or has finished, and clicking it opens that task's
terminal. Close the window and the task goes back out of sight, still
running.

![The Speakeasy task list](preview.png)

Sibling to [Barkeep](https://github.com/ninepointlabs/barkeep) and
[Barback](https://github.com/ninepointlabs/barback): every task is a tab.

## Why

Running three or four agents at once usually means three or four terminal
windows, and within an hour nobody remembers which one is fixing the login
bug, which one is waiting for a yes, and which one finished twenty minutes
ago. Speakeasy keeps the terminals out of sight and gives you one list, by
name, with the ones that need you on top.

## Features

- **Named tasks.** "Fix the login redirect loop", not "terminal 4".
- **Hidden terminals.** Each task is a tmux session on a private socket. No
  window appears until you ask for one; closing the window only hides it.
- **See external sessions.** Press `v` for a Sessions view listing tmux
  sessions on your regular socket (the ones Hermes creates when it hands
  work to Claude Code, say), so you can open and watch them too — even
  though Speakeasy did not start them.
- **Knows when it needs you.**
  - Claude Code reports through hooks: an approval prompt says what it wants
    to do ("Wants to run: npm test"), and a finished turn shows the first line
    of the answer.
  - Codex reports finished turns through its `notify` program.
  - Other agents are watched for their screen going quiet.
  - First-run questions ("trust this folder?", Codex's hook review) are
    recognised and flagged instead of sitting unnoticed.
- **Notifications that open the right terminal.** Click one and that task's
  terminal opens, or comes to the front if it is already open.
- **Other programs can hand you tasks.** `speakeasy mcp` is an MCP server:
  a bot watching your GitHub repos (Grok Bot, Hermes, Claude Code) can pick
  the agent, model and effort, write the title and description, and start
  the task in the repo's local checkout. It shows up in your list like any
  other task.
- **Hear back from tasks.** Every state change (needs you, done, exited,
  stuck) is an event: tail `speakeasy events`, poll the MCP `events` tool,
  or have Speakeasy run a program or call a signed webhook. Any agent or bot
  that starts a task can be told how it went (see
  [Hearing back from tasks](#hearing-back-from-tasks)).
- **Keeps tasks small.** Give a task a limit on files or lines changed and
  it is stopped, and asks for you, when its change grows past it (see
  [Keeping tasks small](#keeping-tasks-small)).
- **Peek without opening.** See the last lines of a task's screen right in the
  panel.
- **Every model on offer.** Claude Code's aliases and pinned versions, the
  models Codex lists for your account, and the models the Antigravity CLI
  lists for your Google account, in a searchable dropdown, with an effort
  setting where the agent has one.
- **Subagents stay invisible.** An agent's own subagents run inside its session;
  you only see the results.
- **Keyboard first.** Everything, from picking a model to confirming a stop,
  works without the mouse.
- **Not only Omarchy.** The engine is one command, `speakeasy`, that runs on
  any Linux with Python 3 and tmux. The bar panel is the Omarchy part.

## Screenshots

| New task | Choosing a model |
|---|---|
| ![New task form](preview1.png) | ![Model dropdown, filtered by typing](preview2.png) |

![Peeking at a task that needs an approval](preview3.png)

## Requirements

| What | Why | Needed? |
|---|---|---|
| Omarchy (Hyprland + the Omarchy shell) | The bar icon, panel and centered window | For the panel |
| Python 3 (standard library; PyGObject when present) | The `speakeasy` engine. PyGObject lets notifications show the task's name (see Security and privacy) | Yes |
| tmux | Keeps each task's terminal alive and hidden | Yes |
| At least one agent CLI | Something to run: `claude`, `codex`, `agy` (Antigravity CLI), `muse`, `grok`, `copilot`, `hermes`, `cursor-agent`, `opencode`, `crush` | Yes |
| notify-send (libnotify) or gdbus | Desktop notifications when PyGObject is missing (generic text only) | Recommended |
| A terminal emulator | To show a task when you open it; `xdg-terminal-exec` is used when present | Yes |

Omarchy already ships Python, notify-send and a terminal. If tmux is missing:
`omarchy pkg add tmux`.

## Install

### From the Omarchy plugin marketplace

```bash
omarchy plugin add https://github.com/ninepointlabs/speakeasy
omarchy plugin enable ninepointlabs.speakeasy --section right
```

### From a clone

```bash
git clone https://github.com/ninepointlabs/speakeasy ~/Projects/speakeasy
cd ~/Projects/speakeasy
./install.sh
```

`install.sh` copies the plugin into
`~/.config/omarchy/plugins/ninepointlabs.speakeasy`, enables it on the right
of the bar, and links `~/.local/bin/speakeasy` so the command is on your
`PATH`. Re-run it after pulling changes.

It only replaces what it put there itself. It stops without changing
anything if `~/.local/bin/speakeasy` is something else, if the plugin folder
is a symlink, not yours, or not a Speakeasy install, or if it is a git
checkout made by `omarchy plugin add` (update that with `omarchy plugin
update ninepointlabs.speakeasy`). The new copy is staged, validated and
swapped in with a rename that rolls back on failure.

### Put the command on your PATH (marketplace installs)

The panel does not need this, but the command line is handy:

```bash
ln -s ~/.config/omarchy/plugins/ninepointlabs.speakeasy/bin/speakeasy ~/.local/bin/speakeasy
```

### Keybindings

Add these to `~/.config/hypr/bindings.lua`. They open Speakeasy in the middle
of the focused screen with the keyboard already in it:

```lua
o.bind("SUPER + A", "Speakeasy tasks", "omarchy-shell ninepointlabs.speakeasy present list")
o.bind("SUPER + ALT + A", "Speakeasy new task", "omarchy-shell ninepointlabs.speakeasy present new")
```

`SUPER + A` toggles the task list; `SUPER + ALT + A` goes straight to the
new-task form. Pick other keys if yours are taken (`hyprctl binds` lists them).
If `speakeasy` is on your `PATH`, `speakeasy ui` and `speakeasy ui new` do the
same and fall back to a terminal when the Omarchy shell is not running.

## Using it

### The bar icon

A cocktail glass. Next to it:

- `!2` in your theme's urgent colour: two tasks need you.
- `✓1`: one task finished and you have not looked at it yet.
- A plain number: tasks still working.

Click it for the panel, dropped from the bar. The keybindings show the same
panel centered on the screen instead.

### The task list

Tasks that need you come first, then finished ones you have not seen, then
the ones still working, then the ended ones. Each row shows the agent, model,
effort and folder, and a line of detail: what an approval is for, or the
first line of the answer.

| Key | Does |
|---|---|
| `↑` `↓` (or `j` `k`) | Pick a task |
| `Enter` | Open its terminal (or bring it to the front) |
| `n` | New task |
| `p` | Peek: the last lines of its screen, updated live |
| `x` | Stop a running task, or remove an ended one; press `x`, `Enter` or `y` again to confirm |
| `c` | Clear completed tasks (done, ended or stopped) that you have checked. A task you haven't opened or peeked at yet keeps its ● and stays |
| `Shift+C` | Clear every completed task, checked or not, after a confirmation |
| `v` | Sessions: external tmux sessions (not started by Speakeasy), to open and watch |
| `s` | Settings |
| `a` | About |
| `Esc` | Cancel a confirmation, close the peek, then close the panel |

### Starting a task

| Key | Does |
|---|---|
| `←` `→` | Choose the agent (on the agent row), or step through models or efforts without opening the list |
| `Tab` / `Shift+Tab` | Next / previous field |
| `Enter` on Model or Effort | Open the list; type to filter ("opus", "4.6", "flash"), `↑` `↓` and `Enter` to pick |
| `Enter` in Title | Go to the description |
| `Enter` in Description | New line |
| `Ctrl+Enter` anywhere | Start the task |
| `Esc` | Back to the list |

**Folder.** New tasks start in your default folder (Settings). To work on an
existing project, go to Folder and browse: the list below it shows your
recent task folders, then the subfolders matching what you have typed, like
tab-completion in a shell (`~/Projects/sto` lists what starts with "sto";
git repositories are marked). `↓` `↑` pick one, `Enter` or `→` steps into
it, `Alt+↑` goes up a level, and `Enter` with nothing picked starts the task
there. The mouse works too: click a folder to step into it.

Only agents installed (and not hidden in Settings) are offered. Speakeasy remembers the
last agent, model and effort you used. The title is what the task is
called everywhere: the list, notifications and the terminal's window title.
If you leave it empty, the first line of the description is used.

### When a task needs you

You get a notification ("Fix the login redirect loop needs you: Wants to run:
bin/rails test …"). Click it, answer the agent in its terminal, and close the
window. The task keeps going, and the list shows it working again.

Every task's terminal has a status line at the bottom with its name and
agent, and a reminder that closing the window only hides it.

### About

The 󰋽 button at the top of the task list (or `a`) shows the version, Nine
Point Labs, when Speakeasy was created, the MIT license (readable in place,
`l`), what Speakeasy does and does not do with your data, the Quickshell, Qt,
Python and tmux versions, and the support address,
[help@ninepointlabs.com](mailto:help@ninepointlabs.com), with *Email* (version
details filled in), *Copy* and *Copy version details* buttons. `Esc` or *Back*
returns to the list. From a keybinding or a terminal:
`omarchy-shell ninepointlabs.speakeasy about`. Without the panel,
`speakeasy about` prints the same facts.

### Settings

Press `s` in the task list (or the Settings button). `↑` `↓` pick a row and
`Enter` or `Space` changes it:

- **Agents:** every agent Speakeasy knows, installed ones first. Set any of
  them to *Hidden* to keep it out of the new-task picker; installed agents
  you never use stay out of the way.
- **Notifications:** on or off.
- **Default folder:** where new tasks start. `Enter` on the row edits it,
  `Enter` again saves.

Speakeasy looks for installed agents on every refresh (every few seconds
while the panel is open), so an agent you install shows up by itself.

## Agents and models

| Agent | Models offered | Effort | How Speakeasy knows its state |
|---|---|---|---|
| Claude Code (`claude`) | The aliases `fable`, `opus`, `sonnet`, `haiku` (always the newest release), `opusplan`, the 1M-context variants, and pinned versions (Opus 5.5 back to 4.1, Sonnet 5.5 back to 4.5, Fable 5.1, Haiku 4.5) | low, medium, high, xhigh, max | Hooks: approval needed, turn finished, working |
| Codex (`codex`) | Whatever Codex lists for your account, read from `~/.codex/models_cache.json`, which Codex keeps up to date | Each model's own reasoning levels | `notify` (turn finished) and a quiet screen |
| Gemini (Antigravity CLI, `agy`) | Whatever `agy models` lists for your account, refreshed in the background every 6 hours | Part of the model name | Quiet screen |
| Muse (`muse`, Meta's Muse Code) | Muse's own catalog (`~/.local/share/muse/model-catalog/`) | Each model's own levels | Quiet screen |
| Grok (`grok`) | Whatever `grok models` lists for your account, refreshed every 6 hours | — | Quiet screen |
| GitHub Copilot (`copilot`) | The agent's default | none to max | Quiet screen |
| Hermes (`hermes`) | The agent's default (runs `hermes chat`) | — | Quiet screen |
| Cursor Agent (`cursor-agent`) | default, composer-2.5, composer-2.5-fast, gpt-5.5, sonnet-4, opus | — | Quiet screen |
| opencode, Crush | The agent's default (add more in the config) | — | Quiet screen |

"Quiet screen" means the task counts as done, or waiting for you, once its
output has not changed for 20 seconds (configurable). It is a good guess, not
a guarantee; Claude Code and Codex report exactly.

`speakeasy models` prints every agent's list. `speakeasy models antigravity
--refresh` asks Antigravity again right away.

### First-run questions

Agents ask a few one-time questions in a new folder. Speakeasy spots them and
marks the task *needs you* with the question, so open the terminal and answer:

- **Trust this folder?** Claude Code, Codex, the Antigravity CLI, Muse and
  Copilot all ask the first time they run in a folder.
- **Sign in:** an agent whose login has expired shows a browser sign-in code;
  the task says so.
- **Hooks need review** (Codex): Codex asks you to approve hooks from
  `~/.codex/hooks.json` in every new session until you trust them once in
  Codex itself.

## Keeping tasks small

A task can carry a change-size limit, so it can't quietly grow into a huge
change. When its change passes the limit, Speakeasy interrupts the agent
(Escape, the same key you'd press), marks the task *needs you* with the
reason, for example `Stopped: 22 files / 610 lines changed (limit 15 / 400)`,
and sends the usual notification. The bar panel shows that line under the
task.

```bash
speakeasy new -t "Fix login" -p "…" -C ~/code/app --max-files 15 --max-lines 400
speakeasy set max-files 15                    # default for every new task (0 = off, the default)
speakeasy set max-lines 400
speakeasy new … --max-files 0                 # no file limit for this one task
speakeasy limit login                         # its limits, and how much it has changed so far
speakeasy limit login --max-files 30 --max-lines 1000   # raise it (or --off) ...
speakeasy send login "continue"               # ... and let it carry on
```

- **What counts:** files changed and lines added + deleted, from the commit
  the task started on (HEAD of the git repository around its folder) to the
  working tree, plus untracked files that git doesn't ignore. Commits the
  agent makes along the way still count. A rename counts as one file. If the
  task starts in a subfolder, the whole repository is measured, so start
  tasks in a clean checkout if you want the numbers to be the task's alone.
- **When it is checked:** for Claude Code after every tool call that can
  change files and when a turn ends; for Codex when a turn ends and every 2
  seconds; for other agents every 2 seconds. A check is `git diff --numstat`
  plus `git ls-files` (each with a 4-second timeout), and checks of one task
  are spaced by 20 times what the last one took, at most 5 seconds apart: a
  small repository is checked after every edit, a large one costs at most
  about 5% of the time. A fast agent can still get a step past the limit
  before it is stopped.
- **It stops once.** After a stop the guard stays tripped: answering the task
  without changing the limit lets it carry on unchecked. Setting a limit with
  `speakeasy limit` re-arms it against the new numbers.
- **Not in git:** a task whose folder is not inside a git repository has no
  guard; its detail line says so when it starts. A folder holding several
  repositories (but not one itself) counts as not in git.
- Tasks started from the panel use the defaults from `set`. A program
  starting tasks over MCP can pass `max_files` / `max_lines` to tighten
  your defaults, never to loosen or turn them off.
- The key sent is the agent's `interruptKeys` (tmux key names, default
  `["Escape"]`). Ctrl-C is not used by default because several agents quit
  on it when idle.

## Hearing back from tasks

Whoever starts a task (you, a bot, another agent) can be told the moment it
needs someone or finishes, instead of polling `speakeasy ls`. Every change
of state is an **event**, and every event:

- is appended to `~/.local/state/speakeasy/events.jsonl` (one JSON object
  per line, `0600`; it rotates to `events.jsonl.1` at 4 MB). Read it with
  `speakeasy events`, or poll the MCP `events` tool;
- goes to the **sinks** that want it: a program run with the event on
  stdin, or a webhook.

```bash
speakeasy events                              # the last 20 events
speakeasy events --follow --json              # stream them, one JSON object per line
speakeasy events --since 41 --task login      # after event 41 (or an evt_ id, or 2026-12-22T10:00:00Z)
```

| Event | When |
|---|---|
| `task.started` | The task was created and its terminal started |
| `task.needs_you` | It is blocked on you; `reason` says why: `permission`, `question`, `idle`, `trust`, `sign_in`, `review`, `attention` |
| `task.done` | The agent finished its turn and is waiting for the next prompt |
| `task.exited` | The agent process ended (`reason` `exited`, with `task.exitCode`), or you stopped it (`stopped`) |
| `task.stuck` | Its status has not changed for `stuckMinutes` (default 20) while running. Once, until the status changes |
| `task.limit_tripped` | The [change-size guard](#keeping-tasks-small) stopped it. This also means *needs you*: it is sent once, as this event, and a sink listening for `needs_you` gets it too |

Each state change is sent once: a second "needs you" from the same prompt,
or a repeated "done", says nothing new and sends nothing.

```json
{"v": 1, "seq": 42, "id": "evt_3f9a1c0d5e7b2a46", "event": "task.needs_you", "time": "2026-12-22T10:04:31+00:00",
 "reason": "permission",
 "task": {"id": "a1b2c3", "title": "Fix login", "agent": "claude", "model": "opus", "cwd": "/home/you/code/app",
          "status": "needs-you", "detail": "Wants to run: npm test", "pendingAsk": "run: npm test",
          "exitCode": null, "createdAt": "…", "updatedAt": "…", "reportTo": ["hermes"], "origin": "Hermes"},
 "git": {"branch": "fix/login", "pr_url": "https://github.com/you/app/pull/12"}}
```

`git` is there when the task is in a git repository: `branch` is read from
`.git/HEAD`, and `pr_url` is the last pull or merge request URL seen on the
task's screen or in its status line (no network lookup), left out if there
is none. A sink with `includeScreen: N` also gets `screen_tail`, the last N
lines of the task's screen (never written to the log).

### Sinks

```bash
speakeasy sink add NAME --command 'PROG [ARG...]' | --webhook URL [--secret-env VAR | --secret-file PATH]
                        [--events needs_you,done,...|all] [--agents claude,codex] [--include-screen N] [--default]
speakeasy sink ls                             # never shows a secret, or a URL's password or query
speakeasy sink test NAME                      # send a test event now and say how it went
speakeasy sink rm NAME
```

- A sink hears every task if it is `--default`, otherwise only the tasks
  that name it: `speakeasy new … --report-to NAME[,NAME]`, `"reportTo":
  [...]` in `--stdin-json`, or `report_to` in the MCP `create_task` tool.
  That is how the program that started a task hears back about it.
- `--events` defaults to everything but `started`.
- A **command** is split into words like a shell would, but no shell runs
  it. It gets the event JSON on stdin and `SPEAKEASY_EVENT`,
  `SPEAKEASY_TASK` and `SPEAKEASY_SINK` in its environment, and has 10
  seconds. It runs in your home folder.
- A **webhook** gets the event POSTed as JSON (5 seconds per try, 3 retries
  after 1, 3 and 9 seconds for errors and 5xx; a 4xx is not retried;
  redirects are not followed). With a secret it is signed the
  [Standard Webhooks](https://www.standardwebhooks.com/) way: `webhook-id`
  (the event's `id`), `webhook-timestamp` and `webhook-signature: v1,<base64
  HMAC-SHA256 of "id.timestamp.body">`, keyed with the base64 part of a
  `whsec_<base64>` secret. The secret is read from the environment variable
  or file you name, at send time; it is never stored in the config, printed
  or logged. A file is the reliable choice: hooks run inside the agent, so
  an environment variable must be set where tmux was first started.
- Delivery happens in a detached background process, so it never slows a
  hook or the bar. A failed delivery is logged as a `sink.failed` event
  naming the sink and the error (never the secret or the URL); failures are
  not sent to any sink.

In `config.json`, sinks look like this (`sink add` writes them):

```json
"sinks": {
  "hermes": { "type": "command", "command": ["/home/you/bin/tell-hermes"], "events": ["needs_you", "done", "exited"] },
  "ci-bot": { "type": "webhook", "url": "https://bot.example.com/speakeasy", "secretFile": "/home/you/.config/speakeasy/ci-bot.secret",
              "default": true, "includeScreen": 20 }
}
```

### Example: a shell script

```bash
cat > ~/bin/speakeasy-log <<'SH'
#!/bin/sh
# One event as JSON on stdin; append a line a person can read.
jq -r '"\(.time) \(.event) \(.task.title): \(.task.detail)"' >> ~/speakeasy-events.txt
SH
chmod +x ~/bin/speakeasy-log
speakeasy sink add mylog --command ~/bin/speakeasy-log --events needs_you,done,exited,stuck
speakeasy new -a claude -t "Fix login" -p "…" -C ~/code/app --report-to mylog
```

### Example: a signed webhook

```bash
# A random secret, kept in a file only you can read.
python3 -c 'import base64,os; print("whsec_" + base64.b64encode(os.urandom(24)).decode())' \
  > ~/.config/speakeasy/bot.secret && chmod 600 ~/.config/speakeasy/bot.secret
speakeasy sink add bot --webhook https://bot.example.com/speakeasy --secret-file ~/.config/speakeasy/bot.secret --default
speakeasy sink test bot
```

The receiver checks the signature with any Standard Webhooks library, or by
hand:

```python
import base64, hashlib, hmac, time

def verify(secret, headers, body):            # body: the raw request bytes
    key = base64.b64decode(secret.removeprefix("whsec_"))
    msg_id, ts = headers["webhook-id"], headers["webhook-timestamp"]
    if abs(time.time() - int(ts)) > 300:
        return False                           # too old: a replay
    mac = hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    want = "v1," + base64.b64encode(mac).decode()
    return any(hmac.compare_digest(want, sig) for sig in headers["webhook-signature"].split())
```

Use `webhook-id` to drop a delivery you have already handled (a retry
after a timeout can arrive twice).

### Without a sink

An MCP client can poll instead: `create_task` returns a `cursor`; call
`events` with `since` set to it, then to each answer's `cursor`. A script
can `speakeasy events --follow --json --task <id>`.

## Command line

Everything the panel does goes through `speakeasy`, so it also works on its
own, on any Linux:

```bash
speakeasy new -i                              # asks for agent, model, effort, title, description, folder
speakeasy new -a claude -m opus -e high -t "Fix login" -p "The redirect after login loops…" -C ~/code/app
speakeasy new -a codex -t "From a file" --prompt=- < task.md   # description from a file or pipe
speakeasy list                                # attention first; * marks results you have not seen
speakeasy open login                          # by id, id prefix, or part of the title
speakeasy open next                           # the task that most needs you
speakeasy open --external my-session          # a tmux session on your regular socket, not a Speakeasy task
speakeasy peek login -n 20                    # last lines of its screen
speakeasy send login "yes, go ahead"          # type a line into it and press Enter
speakeasy rename login "Fix the login loop"    # or - to read the new title from stdin
speakeasy stop login                          # stop, keep it in the list
speakeasy rm login                            # stop and remove
speakeasy clear                               # remove completed tasks you've checked (opened or peeked)
speakeasy clear --include-unchecked           # ...and the ones you haven't looked at yet
speakeasy agents                              # which agents are installed, which are hidden
speakeasy agents --hide crush --show codex    # choose what the new-task picker offers
speakeasy set notify off                      # also: default-cwd PATH, quiet-seconds N, terminal CMD, max-files N, max-lines N, stuck-minutes N
speakeasy limit login --max-files 30          # change-size limit (see Keeping tasks small)
speakeasy events --follow                     # task events as they happen (see Hearing back from tasks)
speakeasy sink add hermes --command ~/bin/tell-hermes   # also: sink ls, sink rm, sink test
speakeasy models [agent] [--refresh]          # which models each offers
speakeasy ui [new]                            # the panel, or a terminal without Omarchy
speakeasy mcp                                 # MCP server on stdio, for other programs (below)
speakeasy about                               # version, license, support address, privacy (--json for programs)
```

`speakeasy new` prints the new task's id; add `--json` for the whole record,
or `-o` to open its terminal straight away. Arguments after `--` go to the
agent itself, e.g. `speakeasy new -a claude -t Review -p "…" -- --permission-mode plan`.
Use `--prompt=…` (with `=`) for a description that starts with `-`.

Text you type on the command line (`-t`, `-p`, `send`, `rename`) is in that
`speakeasy` command's own arguments while it runs, like any command you type.
To keep it out, use `--prompt=-`, `send login -`, `rename login -` (text on
stdin) or `--stdin-json` (title and description as one line of JSON on
stdin, which is what the panel uses).

### From another program (MCP)

`speakeasy mcp` speaks the Model Context Protocol over stdio (standard
library only, like the rest). Add it to any MCP client as a local command:

```json
{ "mcpServers": { "speakeasy": { "command": "/home/you/.local/bin/speakeasy", "args": ["mcp"] } } }
```

For Claude Code: `claude mcp add speakeasy -- ~/.local/bin/speakeasy mcp`.

| Tool | Does |
|---|---|
| `list_agents` | Installed, visible agents with each model's label and effort levels |
| `find_repo` | Where a repo is checked out, by GitHub URL, `owner/name` or name |
| `create_task` | Start a task: `title`, `description`, `agent`, and optionally `model`, `effort`, `repo` or `cwd`, `max_files` / `max_lines` (can only tighten your defaults), and `report_to` (sink names). Returns an events `cursor` |
| `list_tasks` | Tasks and their status, so a bot can avoid starting a duplicate |
| `events` | Task events after a cursor (`since`), optionally for one `task`; returns the next `cursor` (see [Hearing back from tasks](#hearing-back-from-tasks)) |

`find_repo` (and `create_task` with `repo`) looks at the git remotes of the
checkouts in your default folder and `~/Projects`, one or two levels down,
plus every folder a task has used; set `repoRoots` to look elsewhere. A repo
that is not on disk, or is checked out twice, is refused with a message
saying so, rather than started in the wrong folder.

A task started this way records the client's name as its `origin`, and does
not change the agent, model or folder the new-task form remembers for you.
The MCP client cannot pass extra agent arguments (so it cannot turn off
permission prompts), cannot see a task's screen, type into it or stop it:
approvals and answers stay with you.

### Other desktops

Without Omarchy there is no bar icon, but everything else works:
notifications (with any notification daemon that supports actions), opening
terminals, and the list. Bind `speakeasy ui new` and `speakeasy ui` to keys in
your desktop; without the Omarchy shell they open a terminal with the
interactive prompts or the list.

```bash
git clone https://github.com/ninepointlabs/speakeasy
cd speakeasy && ./install.sh --cli     # only links ~/.local/bin/speakeasy
```

## Configuration

Optional, in `~/.config/speakeasy/config.json`:

```json
{
  "defaultCwd": "~/Projects",
  "terminal": "ghostty -e",
  "quietSeconds": 20,
  "notify": true,
  "agents": {
    "codex": { "models": ["", "gpt-5.5"] },
    "gemini-cli": { "name": "Gemini CLI", "bin": "gemini", "modelFlag": "--model", "prompt": "flag:--prompt-interactive", "models": [""] },
    "aider": { "name": "Aider", "bin": "aider", "modelFlag": "--model", "prompt": "flag:--message", "models": [""] }
  }
}
```

| Key | Meaning |
|---|---|
| `defaultCwd` | Folder new tasks start in when none is given |
| `terminal` | Command prefix used to show a task; the tmux attach command is appended. Empty: `xdg-terminal-exec`, then the first common terminal found |
| `quietSeconds` | How long a watched agent's screen must be still before it counts as done or waiting |
| `notify` | `false` turns notifications off |
| `agents` | Override a built-in agent (any field) or add your own |
| `hiddenAgents` | Agent ids left out of the new-task picker (Settings changes this); MCP clients cannot use them either |
| `maxFiles`, `maxLines` | Change-size limits for new tasks (0 = off, the default); see [Keeping tasks small](#keeping-tasks-small) |
| `stuckMinutes` | Minutes a running task's status may stay the same before `task.stuck` is sent (default 20, 0 = off) |
| `sinks` | Where task events go; see [Hearing back from tasks](#hearing-back-from-tasks) |
| `repoRoots` | Folders `find_repo` searches for git checkouts. Default: `defaultCwd` and `~/Projects` |

An agent entry takes `name`, `bin`, `models` (`""` is the agent's default),
`modelLabels`, `modelFlag` (passed as `<flag>=<model>`), and `prompt`: `keys`
(the default: typed into the agent once it is ready), `arg` (the last
argument, after `--`), or `flag:<name>` (passed as `<name>=<prompt>`).
**`arg` and `flag:` are an exception you choose:** they put the prompt in the
agent's process arguments for as long as the agent runs, where other users
on the machine can see it. Every built-in agent uses `keys`. `interruptKeys`
lists the tmux keys that interrupt the agent's turn without quitting it
(default `["Escape"]`), used by the change-size guard.

## How it works

- Each task is a JSON file in `~/.local/state/speakeasy/tasks/`. The command
  touches `~/.local/state/speakeasy/rev` on every change, and the panel watches
  that file, so the bar updates the moment a hook fires.
- Each task runs in `tmux -L speakeasy` (a private server, separate from any
  tmux you use) in a session called `se-<id>`, with a small generated config:
  mouse on, a status line with the task's name, and finished panes kept so you
  can read the final output.
- A small wrapper starts the agent inside that session, records its exit, and,
  for agents without hooks, watches the screen for going quiet.
- Claude Code gets its hooks through `--settings` for that session only. Your
  own Claude settings files are not touched. If they set `disableAllHooks`,
  that is overridden inside Speakeasy tasks, so any hooks of your own run
  there too. Codex gets its `notify` program
  through `-c` the same way.
- `open` attaches a terminal to the session. On Hyprland it focuses a window
  that is already showing the task instead of opening a second one.
- The Antigravity model list is cached in `~/.local/state/speakeasy/models/`.

## Security and privacy

- Nothing leaves your machine except what the agents themselves send. Speakeasy
  makes no network requests of its own, with one exception you set up
  yourself: a webhook sink added with `speakeasy sink add --webhook` is sent
  task events (title, folder, status line; see
  [Hearing back from tasks](#hearing-back-from-tasks)). Command sinks get
  the same events on stdin.
- Webhook secrets are read from the environment variable or file you name
  when an event is sent; they are not stored in the config, and `sink ls`,
  the event log and error messages never show them, or a webhook URL's
  password or query string.
- Task records hold your prompts, so Speakeasy's folders are created `0700`
  and its files `0600`: other users on the machine cannot read them. Folders
  and files left by version 0.1 are tightened on the next run.
- Speakeasy never puts a task's title or prompt in the arguments of any
  process it starts (arguments are readable by every user on the machine,
  through `ps` or `/proc/<pid>/cmdline`), not even briefly:
  - The panel hands the title and description to `speakeasy new` on stdin.
  - The prompt is typed into the agent's terminal through a tmux paste
    buffer fed on stdin, once the agent is ready: after any trust, sign-in or
    other question on its screen has been answered, so a prompt is never
    typed into a menu.
  - The title shown in the terminal's status line is given to tmux as
    commands on stdin (`tmux source-file -`), on start and on rename.
  - Notification text goes to the notification worker on stdin, and the
    worker sends it over D-Bus from inside Python (PyGObject). Without
    PyGObject it falls back to `gdbus` or `notify-send`, which take their text
    as arguments, so they get only a generic line such as "A Speakeasy task
    needs you", never the task's title or the agent's message.
- The remaining exceptions, plainly:
  - Custom agents you configure with `"prompt": "arg"` or `"flag:…"` get the
    prompt as an argument (see Configuration). No built-in agent does.
  - Codex runs its `notify` program with a JSON summary of the finished turn
    as an argument; that is how Codex's `notify` works and is outside
    Speakeasy's hands. Codex builds that JSON itself: it carries Codex's
    last reply and, per Codex's documentation, the messages you sent that
    turn, which for the first turn is the prompt. It never contains the
    Speakeasy title. Speakeasy's hook reads it and exits at once.
  - Text you type on Speakeasy's own command line is in that command's
    arguments, as with any command; each has a stdin form (see Command line).
- Every program is started with an argument list, never through a shell.
  Titles, descriptions and model names are passed as `--flag=value` or after
  `--`, so text that starts with `-` can never turn into an agent option.
- Model names read from other programs (`agy models`, Codex's cache) must look
  like model names or they are ignored. Task ids must be six hex digits before
  they are used in a file path.
- `speakeasy mcp` only talks over its own stdin and stdout; it opens no
  network port. Whatever runs it can start tasks with any installed, visible
  agent in any folder you can read, so add it only to clients you trust.
  `find_repo` strips credentials (`https://user:token@…`) from the remote URLs
  it reports.
- The hooks Speakeasy gives Claude Code only record state and send
  notifications. They never approve anything; approvals are always yours.
- Task records hold the title, description, folder and last status line. They
  stay in `~/.local/state/speakeasy/`.

## Troubleshooting

- **The icon is not on the bar.** `omarchy plugin list | grep speakeasy`
  should say *enabled*; if not, `omarchy plugin enable ninepointlabs.speakeasy
  --section right`.
- **"Speakeasy needs tmux".** `omarchy pkg add tmux`.
- **A task says *needs you* but the notification is gone.** Notifications that
  time out cannot be clicked from the history; open the task from the list.
- **A task stays *starting*.** Open it: the agent is probably asking a
  first-run question.
- **The panel looks stale after an update.** `omarchy restart shell`.
- **A task shows "terminal is gone".** Its tmux session ended (after a reboot,
  say). Remove it with `x`.

## Uninstall

```bash
tmux -L speakeasy kill-server                 # stops every running task
omarchy plugin remove ninepointlabs.speakeasy
rm -f ~/.local/bin/speakeasy
rm -rf ~/.local/state/speakeasy ~/.config/speakeasy
```

Then delete the two Speakeasy lines from `~/.config/hypr/bindings.lua`.
Speakeasy writes nothing else: the agents' own settings are left as they were.

## Development

```bash
python3 -m unittest discover -s test -v       # the engine: commands, hooks, models, a tmux run
./install.sh && omarchy restart shell         # try panel changes
```

The panel can be driven over IPC for testing: `omarchy-shell
ninepointlabs.speakeasy status`, `present list|new`, `key <name>` (`down`,
`enter`, `n`, `p`, `x`, `a`, `l`, `tab`, `open`, `focus:<n>`, `title:<text>`, …), `about`, and
`capture <list|new> <screen> <state-dir>` with `cardGeometry`, which is how the
screenshots above were taken (from a demo task list, without taking the
keyboard).

## Licence

MIT. See [LICENSE](LICENSE).
