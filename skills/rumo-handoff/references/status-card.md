# Status Card

A status card answers, for a user who did not watch the work: what is mine to do now, what is done and how we know, and which decisions are mine. Write the headings and content in the user's language, one or two sentences per item, for the user rather than for agents: commands, steps, and run details belong in plans, handoff documents, and run records.

## Template

```markdown
# <Project> status (updated <date>)

## This stage
<Goal of the current stage in one line. A deadline, review, or exit condition, as a date or condition, only when one is set.>

## Your turn
1. ★ <The one thing that matters most.>
2. <Each other open item for the user. Name it, say what it blocks, and link to its detail when it has one.>
3. <Each decision waiting for the user. Say what needs deciding and what it blocks.>

Waiting on others: <external replies or events, with where to check them>.

## Agents next

- <Each open item for agents. Name it, say when to act or what triggers it, and link to existing detail.>

## Done, and how we know
- <item>: <where it holds and what is still unproven>

## Decisions
- <decision>. Why: <reason>. Who: <you | ⚠ agent, unconfirmed>. <date>

## Details
<Sources that hold open items, such as a proposals or task directory, which pick-up always reads; paths to the handoff, plan, and history file.>
```

## Open Items

- An item stays listed by name until it is done or the user drops it. A link alone, or "and N more", does not count as listing it.
- When the item's detail lives elsewhere, link it; when the item is recorded again, update the existing line instead of adding a second one.
- Register a directory that holds a project's open items under Details, so pick-up reads it even when Git ignores it.

## Evidence

For each done item, say where it holds and what is still unproven: which checks passed, against which entry point or version, whether only code was read and nothing ran, and whether the user tried it. Put behavior the user must still try under "Your turn"; do not append "not tried yet" to items that need no trial by the user. Leave out run IDs and test counts; they belong in the run record or history file.

## Decisions

- Record why when the reason would change how the user judges the decision later.
- Who decided is either the user or an agent. An agent's decision carries ⚠ until the user confirms it; a record that does not show the user's approval counts as the agent's.
- Keep rejected options in the handoff or plan; the card names only what was chosen.

## Staying Current

- Replace stale lines instead of adding below them. The card shows the present, not a history.
- Leave out what goes stale on its own: days left, which agents are running now, empty "none set" fields. Write where to check a running job instead; pick-up checks it live.
- A fact that cannot be verified now is left out or marked unverified, never copied forward.
- Past about 40 lines, first remove duplicates and replace copied detail with links to the plan or report that holds it. Move whatever cannot be found elsewhere, such as finished items, verification history, and decisions that no longer affect the current stage, confirmed or not, word for word into a history file next to the card, keeping their ⚠ marks, and link it under Details. Open items never move out.
