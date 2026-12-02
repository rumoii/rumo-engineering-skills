---
name: rumo-handoff
description: Use when the user asks to wrap up ("收尾"), hand off, pause, or package a task so another session, agent, or client can continue it, or when a new session must pick up earlier work, such as asking for current progress, the next step, or where a topic stands ("看一下当前项目", "汇报一下当前进度", "下一步做什么", "接着上次做", "回忆一下 X 做到哪了") or to continue another agent's session. Do not use for a plain end-of-task summary.
---

# Rumo Handoff

Carry a task across sessions. Wrap up a task when the user asks. Write a handoff document when the user asks for one or a wrap-up leaves work open. In a new session, pick up from the earlier sessions' own records, which already exist, so an ordinary session end needs no document.

## Status Card

A status card is one short page per project that tells the user where it stands: what is theirs to do, what is done and how that is known, and which decisions are theirs. Handoff documents and plans stay the detail for agents. Read [references/status-card.md](references/status-card.md) before writing or updating one.

- Put it where the workspace's instructions say task status or notes go. When they say nothing, ask once where it goes and keep using that place; keep it out of product source trees unless the user puts it there. Keep one card per project: from a linked worktree, find the main checkout through `git rev-parse --git-common-dir` and update the card it uses; never start a second one for the worktree.
- Write it for the user, in the user's language. Verify every fact in it now; where it disagrees with the repository, the repository wins.
- Record a decision as the user's only when the user made or confirmed it. A decision the agent made stays marked unconfirmed until the user confirms it.
- Do not commit it unless asked. Before committing it to a public repository, warn that it holds the user's decisions and local paths.

## Wrap Up

Use when the user says "wrap up" or "收尾", including "先收尾，明天继续". Do not report the wrap-up finished until every item below has a state you checked now.

Asking to wrap up authorizes the cleanup below and nothing else. It never commits, pushes, merges, or deploys; list what is uncommitted or unpushed.

1. **Inventory.** For each repository involved: branch, HEAD, upstream, dirty files, and worktrees. Also the terminals, agents, servers, and processes this task started, and any temporary settings it placed. Only what the session's record proves this task started counts as its own.
2. **Update records.** Bring the task's existing progress records, plan file, and the project's status card up to date: task status, decisions and dead ends, what remains. Create no other new records. When work remains open and the project has no status card, write one without asking whether to, at the place [Status Card](#status-card) gives, so a new session that only looks at the workspace finds where things stand; when nothing remains, do not start one.
3. **Clean up what is provably safe.**
   - An agent still running: leave it and report it.
   - A terminal this task opened, once its agent has ended and its result has been read: close it. Never close this session's own terminal or one the user opened.
   - A process or server this task started: stop it unless the user is still using it. Remove temporary settings this task placed.
   - A worktree this task created, when it is clean, its commits are on the target branch or it has none, no agent, including this session, runs there, and no kept worktree links into it: remove it without force, following `rumo-filesystem-safety` for ignored content and links, such as a `node_modules` linked to the main checkout. Delete its branch only with `git branch -d`; when that refuses, keep the branch and report it. In Orca, use Orca's own worktree and terminal commands. Client-specific (Starling, whose sessions have `STARLING_TOOL_TOKEN` in the environment): removing a worktree or deleting a branch waits for the answer to a `starling ask`, and workers end with `starling close`, as the Starling reference of `rumo-agent-collaboration` describes; without that skill, keep the worktree and branch and report them.
   - An unmerged, dirty, linked-to, or unprovable worktree: keep it, say why, and ask what to do. Do not repair links during a wrap-up.
4. **Handoff document.** When anything remains unfinished, unverified, unmerged, or unpushed, write or update one as [Write A Handoff Document](#write-a-handoff-document) describes. When nothing remains, write none and say so.
5. **Report.** After re-checking the state, give what was cleaned, what was kept and why, the handoff path, the next step, and what needs the user's decision. List the decisions this session added to the status card and every unconfirmed one, ask the user to confirm or correct each, and update the card with the answers.

## Pick Up

Use when this session starts on work that an earlier session or agent did, and the user asks where things stand, what to do next, or to continue.

1. From the project directory, run `scripts/session_digest.py list`. It lists this project's recent Claude Code, Codex, and Kimi Code sessions, including those run in other worktrees of the same repository, newest first, and never reads another project's session content. Discovery reads session ownership metadata before selecting this project's sessions. The newest may be this session: skip the one whose `last_user` is the current request. It hides sessions another agent launched (`headless: true`), such as review lanes; add `--include-headless` to see them.
   - To include additional Claude Code configurations, set `RUMO_HANDOFF_CLAUDE_DIRS` to the directories containing their `projects/` folders, separated by `;` on Windows or `:` on POSIX.
   - When the user names a topic ("where is the recognition work"), has been away for days, or several lines of work may be open, list a window instead: `list --since 14 --limit 30`, adding `--grep '<term|synonym|English term>'` for a topic. `--grep` searches the user's messages, compaction summaries, and titles. Group the sessions into lines of work by their first and last user messages.
2. Read the project's status card first when it has one. Then run `scripts/session_digest.py show <id>` for the latest relevant session, and for one more when it stopped mid-task or points to an earlier one. With several lines of work, show only the latest session of each unfinished line, at most three, with `--budget 15000`. It keeps the user's messages, each turn's final reply, and the latest compaction summary; Codex usually stores its compaction summaries encrypted, so a Codex session often shows none (a plain-text one is shown), and a Codex turn that ended on a commentary message instead of a final reply shows it labelled `agent (commentary)`. When the user names a session, such as `codex resume <id>` or `kimi --session <id>`, show that one. Also read any handoff document or plan file the record names.
3. Check the record against the repository: branch, HEAD, recent commits, dirty files, and any background runs it mentions. When `rumo-agent-collaboration` is installed, also run its `agent_run.py runs --active`, found in `../rumo-agent-collaboration/scripts/` from this skill's directory; the list covers every project, so read each run's `cwd` with `agent_run.py status <run-id>` and treat a run in this repository or one of its worktrees as open work, unless its `status` shows `reported_at` and its outcomes already accept it, following that skill's run-records reference before resuming it. A finished run that was never accepted shows only in the session record that started it. Where they disagree, the repository wins; say so.
4. When a status card exists, lead with it as written, then add where the sessions or the repository disagree with it and what happened after its last update. Report where the work stopped, what was done and verified, what is unfinished or unverified, the recommended next step, and which steps need the user's approval. Do not redo work verified against the current goal; a check verified against a goal the user has since changed no longer proves the work done. Carry forward a decision the user confirmed while its recorded goal and premises still hold; when the user has since changed the goal, or code or runtime evidence contradicts a recorded premise, name the conflict in the report and let the user decide. Agreement among the repository, tests, and record does not settle it, because all three may follow from the same decision. Re-check a decision the record does not show the user confirming, and ask the user to confirm it before building on it. With several lines of work, give each one line led by one status checked against git, in the user's language: pushed, committed but not pushed, uncommitted and verified, uncommitted and unverified, in progress on a branch, reverted, planned but not started, or dropped. Then list at most five recurring problems or dead ends, and end with the single most useful next step.
5. Stop after the report unless the user asked to continue. Approvals in the record covered that session; ask again before commits, pushes, deployments, and other actions that need authorization. Never repeat credentials that appear in a record.

Without session files, such as work from another machine, ask for a handoff document or where the session's record is.

## Write A Handoff Document

Write the document the next agent needs to continue without this conversation, only when the user asks for one or a wrap-up leaves work open.

### Where It Goes

Use the location the user names. Otherwise follow the workspace's convention for task notes; if there is none, ask. Do not commit the document unless asked, and keep it out of product source trees by default.

Make the handoff discoverable without this conversation. When the project has a status card, list the handoff path under its Details. When the workspace's own instructions name a task index, status document, or handoff registry that the next agent reads, add a concise link there with the current state and check that it resolves. Do not edit other tracked files, such as a product README, to point at an uncommitted handoff, and do not create a parallel documentation system. Otherwise give the user the exact path to pass to the receiving agent; ask where to link it when the user expects automatic discovery.

### Gather Facts First

- Re-read the original request and every later decision the user made.
- For each repository involved: path, branch, HEAD, upstream, worktree status, and any worktrees or stashes this task created.
- Commits made in this task, and anything staged, unstaged, or untracked that belongs to it.
- Checks actually run, with commands and results.
- Running processes, terminals, servers, or remote sessions the next agent must know about.
- Approaches tried and abandoned. When the plan lives in a file, point to its decisions and dead ends instead of copying them, and add only what the conversation shows that it lacks; otherwise record them in the document.

Verify each fact now; do not copy it from memory.

### Document Structure

Read [references/handoff-document.md](references/handoff-document.md) before writing one; it holds the section template.

### Rules

- Write for a reader with no access to this conversation; never say "as discussed above".
- Never include passwords, tokens, keys, or private certificate material; name where credentials live instead.
- Keep authorizations explicit: say what the user approved and what still needs approval. A handoff does not transfer approval for actions the user has not granted.
- Prefer facts over narrative and keep it short enough to read in two minutes.
- Writing a handoff covers the document and its necessary navigation link only. To start the receiving agent and confirm it took over, use `rumo-agent-collaboration` after the user authorizes that route. If the skill or route is unavailable, give the user the document and stop.

### Report

Give the document path, how the next agent will discover it, and a three-line summary: where the task stands, the next step, and anything blocked.
