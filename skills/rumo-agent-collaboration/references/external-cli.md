# External CLI Through agent_run.py

Read when the route is another installed agent CLI. `scripts/agent_run.py` runs one non-interactive turn at a time, records it, and resumes the same session by ID. It drives any CLI that has an adapter; see [adapters.md](adapters.md) for the bundled list and for adding one.

## Quick Start

```text
# The user's usable lanes for a role (review or delegate), plus skipped ones with reasons; exit 3 means none usable
python <skill-dir>/scripts/agent_config.py lanes delegate
# The models a CLI offers, with per-model efforts when it reports them
python <skill-dir>/scripts/agent_config.py models <cli>
# Read-only work: runs in the background and opens a progress window; at launch it prints the exact `watch` command on stderr
python <skill-dir>/scripts/agent_run.py start <cli> --cwd <dir> --prompt-file <brief.md> --access read-only [--model <id>] [--effort <level>] [--detach]
# Work that edits files or runs commands: a visible CLI window
python <skill-dir>/scripts/agent_run.py open <cli> --cwd <dir> --prompt-file <brief.md> --access <level> [--model <id>] [--effort <level>] [--report <absolute-report-path> --marker <text> [--marker <text> ...]]
# After report delivery or after the user exits the CLI or closes the window
python <skill-dir>/scripts/agent_run.py status <run-id>
python <skill-dir>/scripts/agent_run.py record <run-id> --outcome accepted|rejected|note --note "<text>"
```

- `start` checks the CLI itself and runs in the background; a progress window shows it. `start` and `open` check the CLI and the adapter's flags themselves, so do not run `list`, `check`, or `show` first for a verified adapter. Only before the first launch through an unverified adapter or one written in this task, run `agent_run.py show` and show the user the full command and known limits. Unverified status alone does not require repeated approval. Official documentation may establish a write mode while `verified` stays null: call it untested, not locally verified.
- The progress window runs `watch` and ends with whether the turn finished, how long it took, and where the result is; `--no-window` skips it.
- Write the brief to a file outside the repository. Use `py -3` instead of `python` on Windows when that is the configured launcher.

## After Launch

- For `start`, tell the user where the progress window is (a tab in the `rumo-agents` window); when it did not open, give the exact `watch` command printed at launch, or `agent_run.py watch` with no run ID, which follows every active run. When `survives_caller` is not true, say that closing this session may also stop the receiver.
- When this client runs background commands and reports their exit, run `start` that way and rely on the exit notification. Otherwise add `--detach` to `start`.
- `open` returns once the window opens, not when the work is done. With `--report` and `--marker`, run `wait` in the background when the client reports its exit. `wait` returns when the receiver writes the report ending with a marker line, or when the CLI closes first. Read the report file directly on delivery. `resume` refuses while the CLI is still open.
- Without report options, tell the user at launch that completion requires exiting the CLI or closing the window. If this client cannot report a background command's exit, end your turn and ask the user to tell you when the report is delivered or the CLI closes. Never promise to check on your own, and do not loop on `wait` or `status`.
- Client-specific (Claude Code): when both sides are Claude Code, you may instead subscribe once to the receiver's idle notice through cross-session messaging, using the run ID as its session name.

The rest of this reference covers:

- [Check First](#check-first): `list`, `check`, `show`, disabled adapters, sign-in
- [Resolve The Model](#resolve-the-model)
- [Access Levels](#access-levels)
- [Run](#run): every command, exit codes, `--detach`, `watch`, the watch window, `wait`, `runs`, `open`
- [Brief Contents](#brief-contents), [Worktrees](#worktrees), [Transfer Through A CLI](#transfer-through-a-cli)

## Check First

```text
python <skill-dir>/scripts/agent_run.py list
python <skill-dir>/scripts/agent_run.py check <cli>
python <skill-dir>/scripts/agent_run.py show <cli> --access read-only [--model <id>] [--executable <path>]
```

- `list` shows each adapter's source, whether it was verified, its access levels, whether the CLI is installed, and `disabled_reason` when execution is blocked.
- `check` confirms the CLI is installed and that its help lists the adapter's declared flags. A failed help command or missing flag exits 2: stop and report it rather than guessing a replacement flag. This does not validate flag values or prove runtime permissions. `version_drift` is a warning to report, not a blocker.
- `show` prints the exact start and resume commands without running anything. Show it to the user before the first launch through an unverified or newly written adapter.
- When the lane specifies a launcher, pass the same `--executable <path>` to `show` and the launch. Recorded interactive recovery commands use that saved launcher; their native access defaults still need inspection before reopening.

`disabled_reason` blocks `check`, `start`, and `resume` before the CLI is invoked; `show` stays available for inspection. Gemini CLI is disabled pending reliable read-only permissions. OpenCode is enabled with a fixed build agent and restricted permissions, and it ignores project configuration, including `AGENTS.md`, so name the guidance files to read in its brief; declared managed configuration paths still block it. A Gemini model behind another client still uses that client's adapter. First-use disclosure does not require another confirmation when the named route, task, and content are already authorized.

A CLI that is installed but not signed in fails on the first turn; never sign in, copy credentials, or change its configuration for the user.

### Subagent Availability In This Invocation

When the task needs the receiving client's own subagents, apply [native.md](native.md) to its actual invocation before claiming they are available. The bundled pi adapter intentionally disables MCP and extension discovery with `--no-mcp` and `--no-extensions`. An installed subagent package does not make its tools available in that invocation. This is a launch restriction, not evidence that pi lacks subagents. Keep the adapter's restrictions; do not remove them or add shell access to recover subagents. If the required child capability or its read-only policy cannot be confirmed, use an already authorized verified route or report the blocker.

## Resolve The Model

Pass the model with `--model`; the record keeps the exact value sent.

- pi: run `pi --list-models <fragment>`, for example `pi --list-models mimo`, and pass the full `provider/id` it prints. Cursor (`cursor-agent --list-models`) and OpenCode (`opencode models`) list models the same way.
- claude: `--model` accepts an alias such as `opus` or a full model ID; pass what the user named.
- codex, qwen, grok, gemini, copilot, aider, cline, goose: pass the name as the user gave it; an unknown name fails on the first turn. Report that failure instead of trying other names.
- More than one listed match for a fragment: ask the user which one.

Without a named model, omit `--model` so the CLI uses its configured default, and report that default from the first turn's output when it shows one.

## Access Levels

`--access` accepts `read-only`, `workspace-write`, or `native-write`. Each adapter maps a level to CLI flags or environment settings. `show` prints the command, environment names, and notes. A missing level is refused. Officially documented development modes may be offered with `verified: null`; that means untested, not locally verified. Pick read-only unless writes were authorized.

`workspace-write` is intended for a working-directory restriction. `native-write` keeps native CLI permissions without promising directory isolation. Disclose default automatic approval and shell availability before launching native-write. Saved records keep the flags they ran with. A tool allowlist is not an OS directory sandbox, so pi's write level is `native-write`: edits without asking, no shell. Wider access still requires approval.

OpenCode native-write permits file edits through the edit tool, with no shell; its `external_directory` permission refuses paths outside the run directory, which is a tool permission rather than an OS sandbox. Other unlisted tools remain denied. Copilot and Aider native-write edit files; the caller executes requested checks. Cline Act has a documented auto-approve default. Goose approve mode can require interaction: if this turn cannot collect approval, stop and report it without changing mode. Goose read-only is chat-only, so include the code or diff in the brief.

## Run

```text
python <skill-dir>/scripts/agent_run.py start <cli> --cwd <dir> --prompt-file <brief.md> --access read-only [--model <id>] [--timeout <seconds>]
python <skill-dir>/scripts/agent_run.py start <cli> --cwd <isolated-dir> --prompt-file <brief.md> --access native-write
python <skill-dir>/scripts/agent_run.py resume <run-id> --prompt-file <follow-up.md>
python <skill-dir>/scripts/agent_run.py start <cli> ... [--detach] [--no-window]
python <skill-dir>/scripts/agent_run.py open <cli> --cwd <dir> --prompt-file <brief.md> --access <level> [--model <id>] [--report <absolute-report-path> --marker <text> [--marker <text> ...]]
python <skill-dir>/scripts/agent_run.py watch [<run-id> [--turn <n>]] [--hold]
python <skill-dir>/scripts/agent_run.py wait <run-id> [--turn <n>]
python <skill-dir>/scripts/agent_run.py runs [--active]
python <skill-dir>/scripts/agent_run.py status <run-id>
python <skill-dir>/scripts/agent_run.py cancel <run-id>
python <skill-dir>/scripts/agent_run.py record <run-id> --outcome accepted|rejected|transferred|note --note "<text>"
```

- Write the brief to a file outside the repository; the script sends it on stdin or as the file the adapter names, never on the command line.
- There is no time limit unless `--timeout` is given; pass one only when the user or a real deadline supplies it, never a guessed duration. A given timeout must be finite and greater than zero. Prompt stdin is backed by the recorded file, so a child that never reads it cannot block the recorder before the timeout.
- Starting and resuming require a reliable process identity implementation, currently Windows and Linux/WSL. Other platforms refuse before launch; inspecting records remains available.
- On Windows the runner prefers a direct `.exe` over a `.cmd` or `.bat` launcher of the same name. When batch launcher arguments are refused, pass an absolute `.exe` path with `--executable` on `start` or `open`; a saved run whose batch launcher is refused needs a new `start` with the direct executable.
- Each subcommand's `--help` lists its options, defaults, and exit codes.
- `start`, `resume`, `open`, `wait`, `status`, `cancel`, and `record` print a UTF-8 JSON summary: state, exit code, session ID, whether the adapter was verified, the path of the final reply, and `interactive_resume` with the directory and command a person uses to continue the session by hand. A CLI error in the summary is the same safe message `watch` shows; the private run record keeps the original diagnostics. `runs` prints a JSON list of runs, and `watch` prints progress text.
- Exit codes: `0` a headless turn finished with a reply, `wait` observed report delivery, or an interactive turn closed with exit code 0 or no exit code; `1` the turn failed, was cancelled, or produced no reply; `2` refused or an I/O/preflight operation failed (inspect the record before retrying); `3` the turn hit the timeout and was stopped. A failed or empty turn is not evidence that work is done or that there is nothing to find.
- `--detach` on `start` or `resume` hands the turn to a recorder process outside the caller's process group and returns once the turn is launched. Exit 0 then means launched, not finished: the summary's `state` stays a running state, and it adds `recorder_pid`, `recorder_pid_started`, `watch` (the command that follows the turn), and `survives_caller`. On Windows `survives_caller` is false when the caller's job object forbids breakaway, so ending the caller's session may also end the recorder; on Linux it is null, because a new session does not survive a cgroup or container teardown. A recorder that does not move the turn past `created` makes `start` exit 2 with the end of `recorder.log` from the run directory.
- Without `--detach`, `start` and `resume` first print one line on stderr with the run ID and the exact `watch` command, then run the turn; stdout carries only the final summary. Give the user that command.
- `watch` without a run ID follows every active headless run on one screen, each line prefixed with the CLI and the end of its run ID, and exits with the highest turn code; it names and skips runs still recorded as running whose process is gone, and with none running it says so and exits 0. `watch` prints one line per event that the adapter's `progress` rules match, such as a tool call or a reply, and skips the brief and other user messages. Without rules it prints an event count every 10 seconds and the start of the final reply. It waits up to a minute for a turn that is not recorded yet, ends with the turn, and exits with the turn's code; it exits 2 when the record still shows a running turn whose process has been gone for a minute, or a turn created but never launched. On a terminal, the output scrolls above a fixed status area showing each turn's state, elapsed time, event count, and current step; the end names the outcome in English and Chinese with the elapsed time and the result path. `--hold` waits for Enter at the end so a window stays readable. Interrupting `watch` leaves the run running.
- By default `start` and `resume` also open a terminal window running `watch --hold` for the new turn, and `--no-window` turns it off; the summary's `window` says whether it opened, how (`wt-tab`, `console`, or `x-terminal-emulator`), and why not. On Windows, every window opens as a tab of one Windows Terminal window named `rumo-agents` when `wt` is available and no argument contains `;`; otherwise as a new console. On Linux it needs `DISPLAY` or `WAYLAND_DISPLAY` and `x-terminal-emulator`, and `opened` means only that the terminal did not fail within a second, not that a window appeared; that path is untested here. A tab uses Windows Terminal's environment, not the caller's.
- `wait` prints the summary when the turn ends and returns the turn's code. For a delivered interactive report it returns 0, unless the turn was cancelled, which returns 1 even after delivery; both `wait` and `status` show `reported_at` and `reported_marker`. That 0 only means a marker arrived; read `reported_marker` to tell a finished report from a stopped one. `watch` prints the marker and continues following the turn. Use `wait` only as a background command in a client that reports its exit.
- `runs` lists recorded runs newest first with their mode, state, and the command to watch an active headless run or reopen a finished session; `--active` keeps only runs still running. An unreadable record appears as an error row.
- `open` starts the adapter's `interactive_start` in a terminal window the user can type into. The window opens the same way as the watch window. The command line carries a pointer to the brief in `turns/1/prompt.md`. The CLI uses the adapter's access flags and asks in the window for anything they do not pre-approve. There is no timeout.
- With `--report`, an absolute path that does not exist yet (a relative one is refused, since the receiver works in `--cwd`; an existing one is refused, since an old report ending in a marker would count as delivered), give the receiver the path and marker in the brief and pass at least one `--marker` (repeat for alternatives). `wait` can return while the turn is still `interactive` when the report was modified after the turn started and its last non-empty line, after trimming whitespace, equals a marker. Without these options, completion is the user exiting the CLI or closing the window. The host records `closed` on CLI exit and makes a best-effort update when the user closes the window.
- Only adapters with a preassigned session offer `interactive_start`. `resume` refuses while the CLI is open and can ask that session for its final report after closing. The bundled claude, qwen, pi, and grok adapters offer `interactive_start`. Codex reports its session in headless events.
- A turn runs until it ends or is cancelled; with `--timeout`, the recorder stops it at that limit. `resume` follows the same background or `--detach` rule as `start` in [After Launch](#after-launch).
- `resume` refuses disabled adapters, a previous turn still running or without a recorded end, and an adapter whose session source is `none`. For a turn with no recorded end, inspect the backend session first. `cancel` can mark it `abandoned` when the process is confirmed gone or its PID has a different strong identity. Unknown identity for a recorded PID, including an old POSIX timestamp, blocks automatic cancellation and recovery. For a `created` turn without a PID, `cancel` records `abandoned` and `launch_unconfirmed: true`. Check manually for an untracked CLI process before resuming. See [records.md](records.md).

## Brief Contents

Give the receiver the goal, the files in scope, the acceptance check, the access it has, what it must not do (commit, push, install, touch files outside scope), and what to return: changed files, checks run with results, and anything unfinished. Withhold your own reasoning and earlier conclusions when you want an independent result. OpenCode does not load project guidance on its own, so its brief must list the guidance files to read first, such as `AGENTS.md`.

## Worktrees

`--cwd` is where the receiver works. For a parallel writer, create a worktree on its own branch from a recorded base commit and point `--cwd` at it. A worktree separates files; it is not a permission sandbox. Remove it only after its branch lands or the user discards it, following `rumo-filesystem-safety` when installed.

## Transfer Through A CLI

Transfer requires a recorded resumable session. Aider, Cline, and Goose are one-turn adapters here: use them for delegation or relay steps, not ownership transfer. Interactive resume commands use native defaults and may differ from recorded access: inspect them before reopening; do not claim they preserve the sandbox.

Keep ownership until the receiver acknowledges the brief and names its next step. With `open`, the user can relay that confirmation from the window. For a headless run, ask the receiver to restate the goal and name its next step in the first reply. Once confirmed, record `--outcome transferred`, point the user to the open window or give them the `interactive_resume` command, and stop changing the task.
