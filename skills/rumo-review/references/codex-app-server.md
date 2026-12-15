# Codex App Server

This file applies only to environments where `codex app-server` is available. Otherwise, use the client-neutral [review backends](loop.md#review-backends) in the loop reference.

## Codex App Server Script

Use `scripts/app_server_review.py` to launch `codex app-server --stdio`, create a temporary review thread, call `review/start`, wait for `exitedReviewMode.review`, and print the final review text. The script exits `2` when the review has a blocking finding or the arguments are invalid, `0` when it has none, and `1` on protocol/runtime failure; with `--json`, an `error` field marks the failures. A line that starts with a priority tag, such as `- [P1] Title`, is judged by its tag: P0–P2 block, P3 does not. Every other line blocks when it mentions P0–P2, blocking, or critical outside a negated statement such as "No blocking findings", even when other findings carry tags; when unsure it blocks. The exit code is a convenience; read the review text before acting on it. If the app-server turn completes without `exitedReviewMode.review`, the script exits `1` and writes diagnostics to stderr instead of a review conclusion; with `--json` it also prints JSON with `error: "missingExitedReviewMode"` and the diagnostics on stdout. If the app-server process exits before the review is available, the script exits `1` and reports the child's exit code and a local log path; with `--json` the error is `processExited`, with `exitCode` and `logPath` in the diagnostics. With `--json`, every other failure also prints a JSON object on stdout. Run the script with `--help` for every option and its default.

The script defaults to `--sandbox read-only`: it asks for no approvals and starts the review only after app-server confirms both the read-only sandbox and that approval policy. When a local Git or shell wrapper cannot run read-only, for example because it must write temporary files, the review fails or reports that it could not read the change. Rerunning with `--sandbox workspace-write` widens what the reviewer may do, so ask the user first, and say in the report which sandbox the review used.

For a selected lane, pass its configured `--model`, `--effort`, and `--executable` when present. The executable is one launcher file path, not a shell command; a `.py` launcher uses the current Python interpreter. Effort is sent as `thread/start.config.model_reasoning_effort`; omitted values keep the client's defaults. A failed launcher or unsupported effort is an error, not a reason to substitute another lane.

Review passes can be long-running; 20-45 minutes is normal for large diffs or busy app-server sessions. `--help` gives the defaults of the overall `--timeout`, the active `thread/read` `--poll-interval`, the no-progress `--idle-timeout`, and `--min-wait-before-idle`. When invoking it through a shell/tool wrapper, set that wrapper's own timeout to at least the script timeout, or omit the wrapper timeout entirely if the environment permits. Do not treat a 10-15 minute wait as a review failure when heartbeat output shows target review item progress or polling state changes; if both the notification stream and active `thread/read` polling show no target review turn state change after the minimum wait window and for the idle timeout, let the script exit with diagnostics and use the retry/fallback rule below.

During `initialize`, the script asks app-server to opt out of unrelated status notifications such as MCP startup, model verification, account updates, and app-list changes. Use `--no-opt-out-noise` only when diagnosing raw notification traffic. Even when those notifications are present, they must not refresh the review idle timer.

The script intentionally does not create ephemeral threads by default because `thread/read(includeTurns=true)` cannot recover items from ephemeral app-server threads. Use `--ephemeral` only when you explicitly prefer no persisted temporary review thread and accept losing active polling recovery.

By default, the script archives the temporary non-ephemeral review thread before exit so active polling does not pollute the user's visible thread list. Use `--keep-review-thread` when you need to inspect the review thread after the run.

During long waits, the script prints progress heartbeat messages to stderr by default, including the review thread id, turn id, elapsed time, remaining timeout, notification count, item count, and last observed event/item type. Intermediate findings are not shown by default. The actual review result is only known after the final `exitedReviewMode.review` text arrives; before that, heartbeat output proves the app-server session is still active but does not prove whether blocking findings exist. Use `--progress-interval <seconds>` to change heartbeat frequency, or `--quiet-progress` only when a caller requires stderr silence.

Use `--show-intermediate` only when you need to inspect visible in-progress review messages while waiting. It prints non-reasoning, non-tool visible text items to stderr, capped by `--intermediate-max-chars`, but those snippets are provisional. Do not extract `must_fix`/`consider` buckets, edit code, or stop the loop from intermediate snippets; wait for the final `exitedReviewMode.review`.

Do not keep retrying app-server review indefinitely. If `app_server_review.py` exits `1` because it timed out or returned `missingExitedReviewMode`, clean up only the review app-server child processes you started and retry once with a long enough wrapper timeout. If the second attempt still has no valid `exitedReviewMode.review`, report that the app-server review backend failed, then follow [loop.md](loop.md#review-backends) for an unavailable route: stop, or continue with a review in the current session only with the user's agreement, and say that review is not independent. Never substitute another provider.

Resolve the script from the installed skill directory, not from a product repo. If the skill path is unclear, locate it from the loaded `SKILL.md` path.

Unix shell:

```bash
python3 <skill-dir>/scripts/app_server_review.py --cwd "$PWD" --target uncommittedChanges --json
```

Windows PowerShell:

```powershell
py -3 <skill-dir>\scripts\app_server_review.py --cwd "$PWD" --target uncommittedChanges --json
```

Target examples:

```bash
python3 <skill-dir>/scripts/app_server_review.py --cwd "$PWD" --target baseBranch --branch origin/main --json
python3 <skill-dir>/scripts/app_server_review.py --cwd "$PWD" --target commit --sha 1234567deadbeef --json
python3 <skill-dir>/scripts/app_server_review.py --cwd "$PWD" --target custom --instructions "Review this fix for auth bypass regressions" --json
```

Do not let the script apply fixes. The script is the review sensor; the calling agent remains responsible for code edits, tests, and the loop decision.

Script regression tests:

```bash
python3 <skill-dir>/scripts/test_app_server_review.py
```

App Server request shape:

```json
{
  "method": "review/start",
  "id": 40,
  "params": {
    "threadId": "<thread-id>",
    "delivery": "inline",
    "target": { "type": "uncommittedChanges" }
  }
}
```

For detached review, use `"delivery": "detached"` and follow `reviewThreadId` in the response. A detached review is useful when the main thread is already busy or when the client wants a separate review transcript.
