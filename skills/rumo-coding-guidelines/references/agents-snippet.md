# Always-On Baseline

Clients load a skill only when its description matches the request, so small edits can skip `rumo-coding-guidelines` and one skill may not bring in the next. Keep the block below in a project's or user's `AGENTS.md` or `CLAUDE.md` so every session has the core rules and the routing: run the installer with `-Baseline` / `--baseline`, run `scripts/baseline_block.py --target <file> --install` from this skill, or paste it by hand. It routes to the skills; it does not replace them.

```markdown
## Engineering baseline (rumo skills)

IMPORTANT: Before non-trivial engineering work, such as a feature, bug fix, refactor, debugging, or any multi-step code change, find the rows below that match and load each of those skills first. General questions and small low-risk edits, such as a typo or a wording fix, need no skill; an edit the risk gate below rates high is never small, even at one line. Skills not listed here are found by their descriptions. A subagent dispatched for a specific task follows its brief instead of this routing.

| When | Load |
| --- | --- |
| Any code change beyond a small low-risk edit | rumo-coding-guidelines |
| Unclear goal, scope, or risky decision | rumo-clarify |
| Agreed multi-step work | rumo-plan |
| Defect or unexplained behavior | rumo-debug, then a failing test before the fix |
| Planning, writing, or assessing tests for a behavior change | rumo-test |
| Before saying done, committing, or pushing | rumo-verify |
| Code review or implementation audit, including review by another model | rumo-review |
| Commit, push, or pull request, only when asked | rumo-git-commit |
| Database writes; deleting files; remote hosts | rumo-database-change-safety; rumo-filesystem-safety; rumo-remote-ops |
| Interfaces other programs read; background work | rumo-interface; rumo-lifecycle-safety |
| Delegating work such as research, design, or open-ended evaluation to another agent or model | rumo-agent-collaboration |
| Wrapping up, resuming, or handing off work | rumo-handoff |
| How or why this repository's code works | rumo-explain |
| Technical comparisons or feasibility research | rumo-research |

- Read the real entry point and call chain before editing; repository instructions override these defaults.
- Do only what was asked and what it necessarily implies: every changed line traces to the request, and you report unrelated problems instead of fixing them. No speculative abstractions, drive-by refactors, or reformatting of neighboring code.
- Risk gate before editing: money, auth, secrets, migrations, and irreversible effects are high at once; durable data, concurrency, interfaces other programs read, untrusted input, personal data, deployment, and dependencies are rated first. When high, write a test that fails before the change, prove the one fact the change is safe because of, and rerun the checks after the last edit.
- Never claim done without fresh evidence; use rumo-verify before handing back.
- In answers, explanations, and reports, say where each factual claim comes from: a run you made, code you read (`file:line`), or inference. Never state an inference as fact.
- After repeated user corrections, offer once to review the session for lessons; start only if the user accepts.
- Full rules: the rumo-coding-guidelines skill.
```
