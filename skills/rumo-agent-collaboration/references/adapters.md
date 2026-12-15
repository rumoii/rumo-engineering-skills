# Adapters

Read when the user names a CLI that has no adapter, when an adapter is unverified, or when `check` reports a missing flag or version drift.

An adapter is a JSON file that tells `agent_run.py` how to drive one CLI: how to start a non-interactive turn, how to pass the prompt, which flags enforce each access level, where the reply and session ID appear in the output, and how to continue the session. The script holds no CLI-specific code.

## Where Adapters Live

- Bundled: `adapters/` in this skill. `agent_run.py list` shows them.
- User: `$RUMO_AGENT_ADAPTERS_DIR`, else `<runs-dir>/adapters/` (by default `~/.rumo-agent-runs/adapters/`). A user adapter with a bundled adapter's name replaces it, and `list`, `check`, and `show` say so.

## Bundled Adapters

| CLI | Status | Access levels |
|---|---|---|
| codex | one read-only turn with model and effort run on 0.162.0; `--skip-git-repo-check` lets it run outside a git repository without widening the sandbox | read-only, workspace-write |
| claude | one read-only turn with model and effort run on 2.1.309 | read-only, workspace-write |
| pi | one read-only turn with effort run on 1.3.0 | read-only, native-write (no shell) |
| qwen | flags checked and one read-only turn run on 0.25.2; one read-only turn fetched a page with `--allowed-tools web_fetch`; on 0.28.0 one read-only and one native-write turn ran | read-only, native-write (edits auto-approved; on 0.28.0 it wrote outside the run directory) |
| grok | one read-only turn with model and effort, and a resume, run on 1.0.70; read-only has no shell tool; on 1.0.88 one read-only turn fetched a page outside grok's default allowlist and searched | read-only |
| cursor (`cursor-agent`) | unverified, from the CLI reference | read-only |
| gemini | disabled: headless Plan Mode can switch to unrestricted implementation | declared read-only is insufficient |
| opencode | one read-only turn, one native-write turn, and a resume run on 2.2.2; one read-only turn fetched a page | read-only, native-write (edit only, no shell) |
| copilot | unverified, from GitHub CLI and SDK event references | read-only, native-write (file tools; no shell) |
| aider | unverified, from options and chat-mode references | read-only, native-write (code edits; caller runs checks) |
| cline | unverified, from CLI and Plan/Act references | read-only, native-write (Act defaults auto-approve) |
| goose | unverified, from command, permission, and output references | read-only (chat only), native-write (approve mode) |

"Flags checked" means each flag appeared in that version's `--help`; it does not prove the whole turn works. Each adapter's `notes` field records what was and was not exercised; `show` prints it.

Gemini's [Plan Mode reference](https://geminicli.com/docs/cli/plan-mode/#non-interactive-execution) says headless mode approves `exit_plan_mode` and then enables unrestricted implementation. Gemini remains disabled. OpenCode uses `--standalone` so the local process loads `OPENCODE_CONFIG_CONTENT`; the background service it uses otherwise ignores that variable. OpenCode also takes its project directory from `PWD`, so the runner sets `PWD` to the run directory for every CLI. Its [config precedence](https://opencode.ai/docs/config/#precedence-order) puts managed settings above that policy, so `refuse_if_exists` refuses execution when a declared managed path exists. The macOS guard includes the entire `/Library/Managed Preferences` directory to cover global and per-user MDM plists; unrelated managed preferences also cause refusal.

OpenCode start and resume select `--agent build`. Its inline configuration repeats the access policy in `agent.build.permission`, so project or global agent permissions cannot re-enable shell, edits, or subagents in read-only mode. `native-write` allows edit only; shell and subagents remain denied. The adapter's `resume_contract` rejects runs recorded before these restrictions.

The adapter also sets `OPENCODE_CONFIG_PROJECT_DISABLE=1`, because a project's local MCP commands and `.opencode` plugins otherwise run even in read-only mode. Global configuration and models still load. The project's `AGENTS.md` does not, so a brief must name the guidance files to read.

A disabled adapter cannot start or resume a turn, including a run saved before it was disabled. A matching `refuse_if_exists` path uses the same refusal flow as `disabled_reason`. `list` reports `usable: false` and the reason; `show` prints its declaration with the same status. `check`, `start`, and `resume` refuse with exit 2 before invoking the CLI. Existing runs still support status, notes, and cancellation when process ownership is confirmed. Resume checks the saved declaration and the current selected adapter for a disable decision; other current settings never replace the saved snapshot. The existing user-over-bundled selection rule still applies.

A resume contract mismatch refuses recovery without changing the saved run. When either the current adapter or the saved snapshot declares `resume_contract`, both must carry the same value: a changed, added, or removed contract requires a new run. A saved `workspace-write` run with no contract on either side resumes only when the current usable adapter still offers `workspace-write` with the same permission settings. The refusal gives the command for a new run. Status remains available but omits the incompatible interactive recovery command.

## Not Included

- Amp: its plugins can rewrite its permission settings; a reliable read-only adapter has not been established.
- Kimi CLI: the documented stdin `--print` mode implicitly enables AFK approval and automatically handles plan-mode switches. The [print-mode reference](https://github.com/MoonshotAI/kimi-cli/blob/main/docs/en/customization/print-mode.md) and the [other published command reference](https://moonshotai.github.io/kimi-code/en/reference/kimi-command) describe different interfaces. No confirmed read-only stdin/file invocation is bundled. Kimi Code 2.6.0 refuses `-p` with `--plan` (`Cannot combine --prompt with --plan.`), and without `--plan` its `-p` follows the user's default permission mode, which may approve everything. Kimi still runs through the Orca route.
- Crush: the [non-interactive implementation](https://github.com/charmbracelet/crush/blob/main/internal/app/app.go) automatically approves the session. No invocation with a reliable read-only boundary has been confirmed.
- agy (Antigravity CLI): on 1.5.12 under Windows 11 23H2, no reliable read-only boundary was found. With `--mode plan --sandbox`, `write_file` still created a file when the user's settings auto-approve tools; `--sandbox` has no effect before Windows 11 24H2. Plan mode with session `--settings` deny rules wrote nothing, but only because the model never called a write tool. With `--mode accept-edits`, the same deny rules refused writes inside the workspace and commands, not writes outside it, even with `allowNonWorkspaceAccess` off, and a `write_file(regex:.*)` rule refused nothing. Print mode does not read the prompt from stdin, though it reads a brief path named in a one-line pointer. The terms do not block it: as of 2026-12-01, [Terms section 6](https://antigravity.google/terms) and the [Antigravity FAQ](https://antigravity.google/docs/faq) allow another harness to call the unmodified `agy` harness, headless `agy -p` included. They forbid using Antigravity entitlements or credentials such as OAuth tokens inside third-party software, using `agy` as a raw model proxy for an external agent loop or inference backend, modifying or bypassing its runtime, and sharing one plan's entitlements across users. An adapter must start the unmodified binary under its own sign-in.
- Devin: its input or output needs code beyond the declarative adapter contract.

These exclusions concern the adapter requirements, not whether each CLI can develop software.

## Fields

| Field | Meaning |
|---|---|
| `name`, `executable` | adapter name used on the command line; program looked up on PATH |
| `verified` | `{"version", "on", "live_run"}` when checked against an installed CLI, else `null` |
| `disabled_reason` | optional nonempty string; prevents checks and execution, while leaving the declaration available to inspect. Omit to enable; null, blank, and non-string values are invalid |
| `refuse_if_exists` | optional list of nonempty path strings without NUL; any existing file or directory disables the adapter. `{env:NAME}` expands from the runner environment; an unset variable skips that entire entry. Omitted or empty lists add no restriction. Resume checks both saved and current declarations |
| `resume_contract` | optional nonempty string without NUL; a current declaration requires the saved adapter snapshot to carry the same value before recovery. Saved records are not migrated or rewritten |
| `help` | list of `{"args", "flags"}`: literal subcommands followed by `--help`; `check` requires exit 0 and every flag in the output |
| `prompt` | `stdin`, or `file` with `{prompt_file}` in the templates. A prompt on the command line is refused |
| `access` | `read-only` (required), optional `workspace-write` and `native-write`, each a list of flags. A missing level is refused |
| `resume_access` | optional per-level flags for resume, when the CLI spells them differently there |
| `model` | flags for a named model, using `{model}`; omitted when the user named none |
| `models` | optional: how `agent_config.py models` finds the models a CLI offers. `{"static": [...]}` for fixed aliases; `{"args", "format": "json", "items", "id", "efforts": {"list", "field"}, "default_effort", "skip"}` for a JSON listing; `{"args", "format": "text", "pattern", "id"}` for text, where the pattern's named groups fill the `id` template such as `{provider}/{model}`. `args` are literal and checked for bypass flags like every template |
| `effort`, `efforts` | optional flags for a reasoning effort, using `{effort}`, and the level names the CLI accepts. A level outside `efforts` is refused; omitted when none is named. Declare both or neither |
| `start`, `resume` | argv templates. `{access}`, `{model}`, and `{effort}` expand to their flag lists; `{session}`, `{cwd}`, `{prompt_file}` are substituted in place |
| `env` | literal environment variables for the child, such as an inline permission config |
| `access_env` | optional mapping from an offered access level to environment variables; overrides `env` for that level, in the child only |
| `session` | `{"source": "preassign"}` (the script passes a new UUID as `{session}`), `{"source": "event", "match", "field"}`, or `{"source": "none"}` (one turn only) |
| `output` | `{"format": "text"}` (all of stdout is the reply) or `{"format": "jsonl", "final", "error", "end"}`. Optional `end` is `{"match": {...}}` for the event that ends a turn; a CLI still running 30 seconds after it is stopped, and the turn is judged by its reply and errors, with `stopped_after_end` recorded |
| `progress` | optional list of rules that `watch` renders as `[label] text` lines; display only |
| `interactive` | args a person uses to reopen the session, with `{session}` |
| `interactive_start` | optional argv for `open`: starts the CLI interactively with `{access}`, `{session}`, optional `{model}`, `{effort}`, and `{run_name}`, and `{opening}`, the script's one-line pointer to the brief. Requires a preassigned session; `{opening}` and `{run_name}` are refused anywhere else |
| `notes` | what was and was not exercised, and any known limit |

A `final` or `error` rule is `{"match": {...}, "field": ..., "pick", "transform"}`. `match` maps dotted paths to required values; an empty `match` takes every event. `field` is a dotted path or a list of candidates; the first nonempty text result wins. `pick` is `last` (default) or `join` for replies streamed in pieces. `transform: "text_parts"` joins the `text` parts of a content array. `error` may be a list of rules.

A `progress` rule uses the same `match` and `field`, plus a nonempty `label` and an optional `label_field` whose value is appended to the label, such as a tool name. Match only assistant output and tool events, never the user's messages, which carry the brief. `watch` uses the current adapter's rules for a run whose snapshot has none.

## Write One

1. Run the installed CLI's `--help` and its non-interactive subcommand's help, or use official documentation when it is unavailable. Record exact source links in `notes`; do not install the CLI without authorization. Find a non-interactive mode, prompt input through stdin or a file, output format, a read-only setting, how web search and page fetching are approved, and session resume if available.
2. No confirmed read-only setting: stop. The CLI cannot be used through this skill.
3. Add `workspace-write` only for a documented working-directory restriction. Otherwise use `native-write` for a documented development mode and disclose the lack of directory isolation, automatic approval defaults, and available tools. Unverified adapters may offer documented write modes, but keep `verified: null` until the local version and help have been checked. Never use a flag that skips approvals or the sandbox. `FORBIDDEN` in the script lists refused strings; checks also reject common short approval aliases, explicit sandbox disabling, and enabled allow-all/auto-approve settings. Use unambiguous long flags instead of `-f` or `-y`.
4. Without a JSON output, use `"output": {"format": "text"}`. Without session IDs, use `"session": {"source": "none"}`; the run is then one turn only.
5. Save it in the user adapter directory with `verified: null`, run `agent_run.py check <name>`, then `show <name> --access <requested-level>`, and show the user the command and adapter before the first launch. Missing CLI means check is unavailable, not passed.
6. After a run, compare the real output with the `final`, `error`, and `session` rules and fix them before relying on the adapter.

## Permission And Output Boundaries

Read-only forbids file writes and shell, not reading the web: research needs search and page fetching. Where a CLI would ask approval for those tools, the read-only level approves them and nothing else: grok `--allow WebFetch`, qwen `--allowed-tools web_fetch`, and OpenCode's `webfetch` permission. Claude Code and grok search without approval. Codex search and page opening come from its built-in `codex_apps` server, so a Codex configuration with `features.apps = false` has no web tools. Pi has no web tools. Qwen search needs a search provider configured in Qwen itself. OpenCode's `websearch` stays denied because on 2.2.2 its first use asks a question a headless turn cannot answer, which fails the turn.

`native-write` permits development through native CLI controls, not an added filesystem sandbox. Use a separate worktree for each parallel writer; the brief still limits authorized files and operations. Approval that the headless turn cannot collect is a blocker, not permission to change modes.

Goose uses `access_env` to select `GOOSE_MODE=chat` for read-only and `approve` for native-write. Chat mode cannot inspect files through tools: include required source or diffs in the brief. Cline Act defaults to automatic tool approval; show that fact before launching. Copilot and Aider develop files without shell execution here; the caller runs requested checks. Aider disables automatic commits, lint, tests, shell suggestions, gitignore changes, and update checks; its histories stay beside the recorded prompt.

Aider, Cline, and Goose are one-turn adapters. No reliable session ID is extracted for Cline; Goose explicitly uses `--no-session`. Do not transfer ownership to these single-turn routes. Copilot preassigns its session UUID and uses it again to resume.

Adapters are trusted executable declarations, not a sandbox for hostile files or CLI startup hooks. Validation checks declared fields, placeholders, help commands, and forbidden strings, including JSON-escaped settings; it cannot prove arbitrary executable behavior or all configuration precedence. Windows batch launchers refuse shell syntax in arguments; use a direct executable for those paths or values. Do not weaken this check or place a prompt in argv.

Output sample provenance is in [the fixture README](../scripts/fixtures/README.md). Constructed samples and mock tests establish parser/rendering behavior only. `verified.live_run` describes historical CLI evidence, not end-to-end acceptance of a modified adapter.

## Version Drift

`check` reports `version_drift` when the installed version differs from `verified.version`. The run still proceeds, because a missing flag already fails `check`; say in your report that the adapter was verified on another version. When a turn fails or the reply is missing after an update, inspect the raw `events.jsonl` before blaming the agent.
