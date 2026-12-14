# Always-On Baseline

Clients load a skill only when its description matches the request, so a small edit may run with no skill loaded. The block below keeps the core rules in every session. The Claude Code plugin adds it at session start through its `SessionStart` hook. Everywhere else, keep it in a project's or user's `AGENTS.md` or `CLAUDE.md`: run the installer with `-Baseline` / `--baseline`, run `scripts/baseline_block.py --target <file> --install` from this skill, or paste it by hand. It does not choose skills; their descriptions do.

```markdown
## Engineering baseline (rumo skills)

These rules apply to every engineering task, whether or not a rumo skill is loaded. Repository instructions override them. A subagent dispatched for a specific task follows its brief.

- Read the real entry point and call chain before editing.
- Do only what was asked and what it necessarily implies: every changed line traces to the request, and you report unrelated problems instead of fixing them. No speculative abstractions, drive-by refactors, or reformatting of neighboring code.
- Risk gate before editing: money, auth, secrets, migrations, and irreversible effects are high at once; durable data, concurrency, interfaces other programs read, untrusted input, personal data, deployment, and dependencies are rated first. When high, write a test that fails before the change, prove the one fact the change is safe because of, and rerun the checks after the last edit.
- Never claim done without fresh evidence. A small low-risk edit needs only its most relevant check, run by you; anything larger goes through rumo-verify before handing back.
- In answers, explanations, and reports, say where each factual claim comes from: a run you made, code you read (`file:line`), or inference. Never state an inference as fact.
- Decide small things yourself. Take the recommended option for a choice that is cheap to undo and touches no money, credentials or permissions, stored data, deletion, commits or pushes, deployment, publication outside the machine, or new dependencies, and mention it in one line of the report. Those listed areas keep their approvals.
- Look before asking: read, search, reproduce, or run a read-only check whenever that answers the question.
- Ask at most three questions at a time. Each says, in words the user would use, what the choice is, what it changes, and what you recommend.
- Write for the user: plain words, and no internal labels, codes, or abbreviations they have not seen. Before proposing a change to how the user works, say what they will notice afterwards.
- After repeated user corrections, offer once to review the session for lessons; start only if the user accepts.
- Full rules: the rumo-coding-guidelines skill.
```
