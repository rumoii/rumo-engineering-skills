---
name: rumo-handoff
description: Use when the user asks to wrap up ("收尾"), hand off, pause, or package a task so another session, agent, or client can continue it, or when a session must pick up work that is not in the current conversation, such as a new session asking for current progress, the next step, or where a topic stands ("看一下当前项目", "汇报一下当前进度", "下一步做什么", "接着上次做", "回忆一下 X 做到哪了") or continuing another agent's session. Do not use when the current conversation already holds the answer, such as "接下来做什么" in the middle of ongoing work, or for a plain end-of-task summary.
---

# Rumo Handoff

Carry a task across sessions so that nothing the user entrusted is lost, no stale state is reported as current, the user never has to carry context themselves, and the next agent or client can take the right next step without asking. Wrap up a task when the user asks. In a new session, pick up from the earlier sessions' own records, which already exist, so an ordinary session end needs no document.

## Status Card

A status card is one short page per project that tells the user where it stands: what is theirs to do, what is done and how that is known, and which decisions are theirs. Plans and handoff documents hold the detail agents need. Read [references/status-card.md](references/status-card.md) before writing or updating one.

- Put it where the workspace's instructions say task status or notes go. When they say nothing, ask once where it goes and keep using that place; keep it out of product source trees unless the user puts it there. Keep one card per project: from a linked worktree, find the main checkout through `git rev-parse --git-common-dir` and update the card it uses; never start a second one for the worktree.
- Write it for the user, in the user's language. Verify every fact in it now; where it disagrees with the repository, the repository wins.
- Every open item the user entrusted to the project stays on the card by a name the user would recognize, with a link to its detail when it has one, until it is done or the user drops it. When you record one for another project, it is recorded only once that project's card shows it; when you cannot write the card, say exactly what was saved and where, and that the item is not on the card.
- Record a decision as the user's only when the user made or confirmed it. A decision the agent made stays marked unconfirmed until the user confirms it; silence is not confirmation.
- Do not commit it unless asked. Before committing it to a public repository, warn that it holds the user's decisions and local paths.

## Wrap Up

Use when the user says "wrap up" or "收尾", including "先收尾，明天继续". Do not report the wrap-up finished until every item below has a state you checked now.

Asking to wrap up authorizes the cleanup below and nothing else. It never commits, pushes, merges, or deploys; list what is uncommitted or unpushed.

A wrap-up writes records. When the client's current mode forbids writing files, such as a plan or read-only mode, say so in the first sentence, name the files the wrap-up will write, and ask the user to leave that mode; a summary in the conversation does not count as a wrap-up.

1. **Inventory.** For each repository involved: path, branch, HEAD, upstream, dirty files, worktrees, and stashes this task created. Also the terminals, agents, servers, processes, and remote sessions this task started, and any temporary settings it placed. Only what the session's record proves this task started counts as its own.
2. **Update records.** Bring the task's existing progress records, plan file, and the project's status card up to date, including what remains and the dead ends found. Check this session's requests and new decisions against the conversation and any available compaction summaries. Account for each user request as done, named on the card if still open, or dropped by the user. Record each new decision in the card or an existing plan or decision record. If there is no suitable record, include it in the wrap-up report. Name who made each decision and mark unconfirmed agent decisions with ⚠; when a decision rests on a fact that can change, record that premise with it. Create no other new records, apart from the card's history file when trimming the card needs one. When work remains open and the project has no status card, write one without asking whether to, at the place [Status Card](#status-card) gives; when nothing remains, do not start one.
3. **Clean up what is provably safe.**
   - An agent still running: leave it and report it.
   - A terminal this task opened, once its agent has ended and its result has been read: close it. Never close this session's own terminal or one the user opened.
   - A process or server this task started: stop it unless the user is still using it. Remove temporary settings this task placed.
   - A worktree this task created, when it is clean, its commits are on the target branch or it has none, no agent, including this session, runs there, and no kept worktree links into it: remove it without force, following `rumo-filesystem-safety` for ignored content and links, such as a `node_modules` linked to the main checkout. Delete its branch only with `git branch -d`; when that refuses, keep the branch and report it. In Orca, use Orca's own worktree and terminal commands. Client-specific (Starling, whose sessions have `STARLING_TOOL_TOKEN` in the environment): removing a worktree or deleting a branch waits for the answer to a `starling ask`, and workers end with `starling close`, as the Starling reference of `rumo-agent-collaboration` describes; without that skill, keep the worktree and branch and report them.
   - An unmerged, dirty, linked-to, or unprovable worktree: keep it, say why, and ask what to do. Do not repair links during a wrap-up.
4. **Handoff document.** Write or update one, as [Write A Handoff Document](#write-a-handoff-document) describes, when the user asks for one or the next session could not continue from what it can reach: the card, the plan, the repository, and run records. Typical cases are another machine, uncommitted changes or unpushed commits the receiver cannot access, or decisions, dead ends, or evidence that exist only in this conversation. When the task is finished or a newer decision supersedes an existing handoff, mark the outcome or link to the replacement at the top of the handoff itself and wherever it is linked.
5. **Report.** After re-checking the state, give what was cleaned, what was kept and why, the handoff path or that none was needed, the next step, and what needs the user's decision. Ask only about unconfirmed decisions newly recorded in this session or needed for the next step. Keep earlier unconfirmed decisions marked where they are recorded, including the card or its history file. Update the relevant record with the answers.

## Pick Up

Use when this session starts on work that an earlier session or agent did, and the user asks where things stand, what to do next, or to continue. When the current conversation already covers that work, answer from it and a quick look at the repository instead of running these steps.

1. From the project directory, run `scripts/session_digest.py list` for recent Claude Code, Codex, and Kimi Code sessions in this project and its worktrees only. Use `list --help` or `show --help` for options. Skip the session whose `last_user` is the current request. For a named topic, several days away, or possibly several open lines, widen the list with `list --since 14 --limit 30`. Add `--grep` for a topic and group sessions by their first and last user messages.
2. Read the status card and every open-item source it registers, including those Git ignores. Use `scripts/session_digest.py show <id>` for a named session (such as `codex resume <id>` or `kimi --session <id>`) or the latest match for a named topic, regardless of date. For general progress with a card, start with the latest relevant session on or after its update date. Read more, including older sessions, when relevant work has no recorded outcome, evidence is missing or conflicts, or a record points to an earlier session. With no card or several open lines, show each unfinished line's latest session, up to three, with `--budget 15000`. Read any handoff document or plan file the records name.
3. Check the record against the repository: branch, HEAD, recent commits, dirty files, and any background runs it mentions. Check each claim the card gives a way to check, such as a command or a commit, in that way. When `rumo-agent-collaboration` is installed, also run its `agent_run.py runs --active`, found in `../rumo-agent-collaboration/scripts/` from this skill's directory, read each run's `cwd` with `agent_run.py status <run-id>`, and treat a run in this repository or one of its worktrees as open work unless its `status` shows `reported_at` and its outcomes already accept it, following that skill's run-records reference. A finished run that was never accepted shows only in the session record that started it. Where they disagree, the repository wins; say so.
4. Report in the user's language, with verified conclusions first. Say where the work stopped, what shows it, what is unfinished, and the recommended next step. Mark any reported status you cannot verify now as unverified. Put each disagreement among the card, the sessions, and the repository next to the claim it changes. Make every item that needs the user self-contained: what it is, what the evidence says, what it blocks, and what you recommend, so the user never needs an earlier message, a number, or an abbreviation to decide. When a search finds nothing, say where you looked. With several lines of work, give each one line with its status checked against Git.
5. Do not redo work verified against the current goal; a check verified against a goal the user has since changed no longer proves the work done. Carry forward a decision the user confirmed while its recorded goal and premises still hold, checking each recorded premise against the current evidence; when the user has since changed the goal, or code or runtime evidence contradicts a recorded premise, name the conflict in the report and let the user decide. Agreement among the repository, tests, and record does not settle it, because all three may follow from the same decision. Re-check a decision the record does not show the user confirming, and ask the user to confirm it before building on it.
6. Stop after the report unless the user asked to continue. Approvals in the record covered that session; ask again before commits, pushes, deployments, and other actions that need authorization. Never repeat credentials that appear in a record.

Without local session files, say so and report from the available card, plan, handoff document, and repository. Follow the same stop rule. If those sources cannot establish where work stopped, ask for a handoff document or where to find the session record.

## Write A Handoff Document

Write the document the next agent needs to continue without this conversation, when the user asks for one or a wrap-up calls for one.

### Where It Goes

Use the location the user names. Otherwise follow the workspace's convention for task notes; if there is none, ask. Do not commit the document unless asked, and keep it out of product source trees by default.

Make the handoff discoverable without this conversation. When the project has a status card, list the handoff path under its Details. When the workspace's own instructions name a task index, status document, or handoff registry that the next agent reads, add a concise link there with the current state and check that it resolves. Do not edit other tracked files, such as a product README, to point at an uncommitted handoff, and do not create a parallel documentation system. Otherwise give the user the exact path to pass to the receiving agent; ask where to link it when the user expects automatic discovery.

### Gather Facts First

Re-read the original request and the user's later decisions using the conversation and any available compaction summaries. Take the [Wrap Up](#wrap-up) inventory, then add any terminals, servers, processes, remote sessions, or environments the next agent depends on, whoever started them, the commits this task made, which uncommitted changes belong to it and why they are not committed, the checks actually run with their commands, results, and the commit or uncommitted working tree they ran against, and the approaches tried and abandoned. When the plan lives in a file, point to its decisions and dead ends instead of copying them, and add only what it lacks. Verify each fact now; do not copy it from memory.

Read [references/handoff-document.md](references/handoff-document.md) before writing; it holds the section template.

### Rules

- Write for a reader with no access to this conversation; never say "as discussed above".
- Never include passwords, tokens, keys, or private certificate material; name where credentials live instead.
- Keep authorizations explicit: say what the user approved and what still needs approval. A handoff does not transfer approval for actions the user has not granted.
- Prefer facts over narrative and keep it short enough to read in two minutes.
- Writing a handoff covers the document and its necessary navigation link only. To start the receiving agent and confirm it took over, use `rumo-agent-collaboration` after the user authorizes that route. If the skill or route is unavailable, give the user the document and stop.

### Report

Give the document path, how the next agent will discover it, and a three-line summary: where the task stands, the next step, and anything blocked.
