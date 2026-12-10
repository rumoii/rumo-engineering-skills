# Handoff Document

A handoff document lets the next agent continue without this conversation. Fill each section from facts verified now; drop a section only when it would be empty.

```markdown
# Handoff: <task>

## Goal
One or two sentences, plus acceptance criteria.

## Decisions
What was decided, with the reason when it matters, and who decided each: the user, or an agent, marked unconfirmed until the user confirms it. Mark anything still open.

## State
One baseline line per repository: repository or worktree, branch @ commit, and what the checks ran against, a commit or the uncommitted working tree; the receiver compares it with what it sees now.
Then only what Git cannot show: which uncommitted changes belong to this task and why they are not committed, unpushed commits with where they are and who may push them, stashes this task created and why they remain, temporary settings still in effect and where they apply, running processes and environments the work depends on, and material outside the repository. When the receiver may be on another machine or worktree, say how it gets that material and the uncommitted changes, and which missing piece would block the first step.

## Verified / Not Verified
What was checked, how, and against which commit or working tree; what remains unproven and why.

## Next Steps
Ordered, concrete actions. Mark steps that need user approval.

## Dead Ends And Pitfalls
One line each: an approach dropped or a trap hit, why, how it was resolved when it was, and where the evidence is. When the plan file already records them, link its section and list only what it lacks.

## Resume
The first thing to check, what it should show, and where to stop when it shows something else; then the command or read that continues the work.
```
