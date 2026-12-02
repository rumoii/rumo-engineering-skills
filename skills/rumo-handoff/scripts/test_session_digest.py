#!/usr/bin/env python3
"""Tests for session_digest.py against small constructed Claude Code, Codex, and Kimi Code session files; no model is called."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parent / "session_digest.py"


def claude_line(kind: str, content: object, time: str, cwd: str, **extra: object) -> dict:
    return {"type": kind, "message": {"role": kind, "content": content}, "timestamp": time, "cwd": cwd,
            "entrypoint": "cli", "isSidechain": False, **extra}


def codex_message(role: str, text: str, time: str, phase: str | None = None) -> dict:
    kind = "output_text" if role == "assistant" else "input_text"
    payload = {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}
    if phase:
        payload["phase"] = phase
    return {"type": "response_item", "timestamp": time, "payload": payload}


def kimi_message(role: str, text: str, time: str, final: bool = False) -> dict:
    content = [{"type": "text", "text": text}]
    message = {"role": role, "content": content}
    if role == "user":
        meta = {"createdAt": time, "origin": {"kind": "user"}}
    else:
        content.insert(0, {"type": "think", "think": "KIMI PRIVATE THOUGHT"})
        meta = {"finish": {"finishReason": "completed" if final else "tool_calls"}}
    moment = datetime.fromisoformat(time.replace("Z", "+00:00")).timestamp()
    return {"type": "agent.message.appended", "time": int(moment * 1000),
            "message": {"message": message, "meta": meta}}


def write_jsonl(path: Path, records: list[dict]) -> None:
    """Write the records and date the file by its last timestamp, as a client that stopped writing then would."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")
    stamps = [record["timestamp"] for record in records if record.get("timestamp")]
    if stamps:
        moment = datetime.fromisoformat(max(stamps).replace("Z", "+00:00")).timestamp()
        os.utime(path, (moment, moment))


class SessionDigestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.project = root / "work" / "my_app"
        self.other = root / "work" / "other-app"
        self.project.mkdir(parents=True)
        self.other.mkdir(parents=True)
        self.claude_home = root / "claude home"
        self.codex_home = root / "codex home"
        self.kimi_home = root / "kimi home"
        self.env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude_home), "CODEX_HOME": str(self.codex_home),
                    "KIMI_CODE_HOME": str(self.kimi_home)}
        self.env.pop("RUMO_HANDOFF_CLAUDE_DIRS", None)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def claude_dir(self, project: Path, config_root: Path | None = None) -> Path:
        return (config_root or self.claude_home) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(project))

    def run_digest(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), "--cwd", str(self.project), *args],
                              capture_output=True, text=True, encoding="utf-8", env=self.env, timeout=60)

    def listing(self) -> list[dict]:
        result = self.run_digest("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def seed_claude(self) -> None:
        cwd = str(self.project)
        write_jsonl(self.claude_dir(self.project) / "aaaa1111.jsonl", [
            {"type": "ai-title", "aiTitle": "add-export"},
            claude_line("user", "<local-command-caveat>ignore</local-command-caveat>", "2026-10-20T01:00:00Z", cwd),
            claude_line("user", "Add a CSV export.<system-reminder>injected</system-reminder>", "2026-10-20T01:00:01Z", cwd),
            claude_line("assistant", [{"type": "text", "text": "I will read the code first."}], "2026-10-20T01:00:02Z", cwd),
            claude_line("assistant", [{"type": "tool_use", "id": "t1", "name": "Read", "input": {}}], "2026-10-20T01:00:03Z", cwd),
            claude_line("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "SECRET FILE BODY"}], "2026-10-20T01:00:04Z", cwd),
            claude_line("assistant", [{"type": "text", "text": "Export added; tests pass."}], "2026-10-20T01:00:05Z", cwd),
            claude_line("assistant", [{"type": "text", "text": "side task"}], "2026-10-20T01:00:06Z", cwd, isSidechain=True),
            claude_line("user", "meta note", "2026-10-20T01:00:07Z", cwd, isMeta=True),
            claude_line("user", "<command-name>/compact</command-name><command-args>keep the plan</command-args>", "2026-10-20T01:00:08Z", cwd),
            claude_line("user", [{"type": "text", "text": "Summary: export done, docs pending."}], "2026-10-20T01:00:09Z", cwd, isCompactSummary=True),
            claude_line("user", "Now write the docs.", "2026-10-20T01:00:10Z", cwd),
            claude_line("assistant", [{"type": "tool_use", "id": "q1", "name": "AskUserQuestion", "input": {}}], "2026-10-20T01:00:10Z", cwd),
            claude_line("user", [{"type": "tool_result", "tool_use_id": "q1", "content": 'The user answered: "Format?"="Markdown"'}], "2026-10-20T01:00:10Z", cwd),
            claude_line("user", [{"type": "tool_result", "tool_use_id": "q1", "content": 'The user answered: "Format?"="Markdown"'}], "2026-10-20T01:00:10Z", cwd),
            claude_line("assistant", [{"type": "tool_use", "id": "p1", "name": "ExitPlanMode", "input": {}}], "2026-10-20T01:00:10Z", cwd),
            claude_line("user", [{"type": "tool_result", "tool_use_id": "p1", "content": "User has approved your plan.\n\nYour plan has been saved to: C:\\plans\\docs.md\nmore"}], "2026-10-20T01:00:10Z", cwd),
            claude_line("assistant", [{"type": "text", "text": "Docs written."}], "2026-10-20T01:00:11Z", cwd),
            {"type": "partial"},
        ])
        session = self.claude_dir(self.project) / "aaaa1111.jsonl"
        moment = session.stat().st_mtime
        with session.open("a", encoding="utf-8") as handle:
            handle.write('{"type": "user", "message": {"content": "half a li')
        os.utime(session, (moment, moment))
        write_jsonl(self.claude_dir(self.other) / "bbbb2222.jsonl", [
            claude_line("user", "Other project secret plan", "2026-10-20T02:00:00Z", str(self.other)),
        ])

    def seed_codex(self) -> None:
        day = self.codex_home / "sessions" / "2026" / "10" / "21"
        write_jsonl(day / "rollout-a.jsonl", [
            {"type": "session_meta", "payload": {"id": "cccc3333", "cwd": str(self.project).upper() if os.name == "nt" else str(self.project),
                                                 "originator": "codex-tui", "source": "cli"}},
            codex_message("user", "# AGENTS.md instructions for x\n\n<INSTRUCTIONS>rules</INSTRUCTIONS>", "2026-10-21T01:00:00Z"),
            codex_message("user", "<environment_context>cwd</environment_context>", "2026-10-21T01:00:01Z"),
            codex_message("user", "Review the export.", "2026-10-21T01:00:02Z"),
            codex_message("assistant", "Reading the diff.", "2026-10-21T01:00:03Z", "commentary"),
            codex_message("assistant", "One P2 finding.", "2026-10-21T01:00:04Z", "final_answer"),
            {"type": "response_item", "timestamp": "2026-10-21T01:00:05Z", "payload": {"type": "function_call_output", "output": "TOOL NOISE"}},
        ])
        write_jsonl(day / "rollout-b.jsonl", [
            {"type": "session_meta", "payload": {"id": "dddd4444", "cwd": str(self.project), "originator": "codex_exec", "source": "exec"}},
            codex_message("user", "Perform a read-only review.", "2026-10-21T02:00:00Z"),
            codex_message("assistant", "No findings.", "2026-10-21T02:00:01Z"),
        ])
        write_jsonl(day / "rollout-c.jsonl", [
            {"type": "session_meta", "payload": {"id": "eeee5555", "cwd": str(self.other), "originator": "codex-tui", "source": "cli"}},
            codex_message("user", "Other project secret plan", "2026-10-21T03:00:00Z"),
        ])

    def seed_kimi(self) -> None:
        session_id = "session_gggg7777"
        session_dir = self.kimi_home / "sessions" / "wd_my_app_hash" / session_id
        wire = session_dir / "agents" / "main" / "wire.jsonl"
        write_jsonl(wire, [
            {"type": "profile.bind", "systemPrompt": "KIMI SYSTEM PROMPT", "environmentDisclosure": {"cwd": str(self.project)}},
            kimi_message("user", "Review the Kimi export.", "2026-10-22T01:00:00Z"),
            kimi_message("assistant", "Reading the Kimi diff.", "2026-10-22T01:00:01Z"),
            kimi_message("assistant", "One Kimi finding.", "2026-10-22T01:00:02Z", final=True),
            {"type": "agent.message.appended", "time": 1767229203000,
             "message": {"message": {"role": "user", "content": [{"type": "text", "text": "KIMI INJECTED CONTEXT"}]},
                         "meta": {"origin": {"kind": "injection"}}}},
            # Kimi records a loaded skill and a message the user types mid-turn with the same meta;
            # only the skill-loaded element tells them apart, whatever sentence precedes it.
            {"type": "agent.message.appended", "time": 1767229203500,
             "message": {"message": {"role": "user", "content": [{"type": "text",
                                     "text": "KIMI SKILL PREAMBLE\n<skill-loaded name=\"rumo-review\" trigger=\"model-tool\">KIMI SKILL INSTRUCTIONS</skill-loaded>"}]},
                         "meta": {"origin": {"kind": "user", "inTurn": True}}}},
            {"type": "context.apply_compaction", "summary": "Summary: Kimi export done, docs pending.",
             "time": 1767229204000},
            kimi_message("user", "Now write the Kimi docs.", "2026-10-22T01:00:05Z"),
            {"type": "agent.message.appended", "time": 1767229205500,
             "message": {"message": {"role": "user", "content": [{"type": "text", "text": "Keep the header row."}]},
                         "meta": {"origin": {"kind": "user", "inTurn": True}}}},
            kimi_message("assistant", "Kimi docs written.", "2026-10-22T01:00:06Z", final=True),
            {"type": "agent.message.appended", "time": 1767229207000,
             "message": {"message": {"role": "tool", "content": [{"type": "text", "text": "KIMI TOOL NOISE"}]}}},
            {"type": "partial"},
        ])
        state = {"id": session_id, "cwd": str(self.project), "title": "kimi-export"}
        (session_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
        write_jsonl(self.kimi_home / "session_index.jsonl", [
            {"sessionId": session_id, "sessionDir": str(session_dir), "workDir": str(self.project)},
            {"sessionId": "session_hhhh8888", "sessionDir": str(self.kimi_home / "missing-other"),
             "workDir": str(self.other)},
        ])

    def test_lists_only_this_projects_sessions_newest_first(self) -> None:
        self.seed_claude()
        self.seed_codex()
        self.seed_kimi()
        rows = self.listing_with("--include-headless")
        self.assertEqual([row["id"] for row in rows], ["session_gggg7777", "dddd4444", "cccc3333", "aaaa1111"])
        self.assertNotIn("Other project", json.dumps(rows))
        by_id = {row["id"]: row for row in rows}
        self.assertTrue(by_id["dddd4444"]["headless"])
        self.assertFalse(by_id["cccc3333"]["headless"])
        self.assertEqual(by_id["aaaa1111"]["title"], "add-export")
        self.assertEqual(by_id["session_gggg7777"]["title"], "kimi-export")
        self.assertEqual(by_id["session_gggg7777"]["user_turns"], 3)
        self.assertEqual(by_id["aaaa1111"]["first_user"], "Add a CSV export.")
        self.assertEqual(by_id["aaaa1111"]["last_user"], "Now write the docs.")

    def test_additional_claude_root_lists_and_shows_only_project_sessions(self) -> None:
        self.seed_claude()
        extra = self.claude_home.with_name("extra claude")
        for project, session_id in ((self.project, "extra-session"), (self.other, "other-session")):
            write_jsonl(self.claude_dir(project, extra) / f"{session_id}.jsonl", [
                claude_line("user", f"Work on {session_id}.", "2026-10-22T01:00:00Z", str(project)),
            ])
        self.assertEqual([row["id"] for row in self.listing()], ["aaaa1111"])
        self.env["RUMO_HANDOFF_CLAUDE_DIRS"] = os.pathsep.join(map(str, (extra, self.claude_home, extra)))
        self.assertEqual([row["id"] for row in self.listing()], ["extra-session", "aaaa1111"])
        shown = self.run_digest("show", "extra-session")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("user: Work on extra-session.", shown.stdout)

    def test_config_roots_sharing_claude_projects_list_each_session_once(self) -> None:
        self.seed_claude()
        alias = self.claude_home.with_name("linked claude")
        alias.mkdir()
        if os.name == "nt":
            from _winapi import CreateJunction

            CreateJunction(str(self.claude_home / "projects"), str(alias / "projects"))
        else:
            (alias / "projects").symlink_to(self.claude_home / "projects", target_is_directory=True)
        self.env["CLAUDE_CONFIG_DIR"] = str(self.claude_home.with_name("empty primary"))
        self.env["RUMO_HANDOFF_CLAUDE_DIRS"] = os.pathsep.join(map(str, (self.claude_home, alias)))
        self.assertEqual([row["id"] for row in self.listing()], ["aaaa1111"])

    def test_show_rejects_the_same_claude_session_id_in_distinct_roots(self) -> None:
        self.seed_claude()
        extra = self.claude_home.with_name("extra claude")
        write_jsonl(self.claude_dir(self.project, extra) / "aaaa1111.jsonl", [
            claude_line("user", "Another session.", "2026-10-22T01:00:00Z", str(self.project)),
        ])
        self.env["RUMO_HANDOFF_CLAUDE_DIRS"] = str(extra)
        shown = self.run_digest("show", "aaaa1111")
        self.assertEqual(shown.returncode, 2, shown.stdout)
        self.assertIn("2 sessions of this project match", shown.stderr)

    def test_lists_and_shows_sessions_from_sibling_worktrees_only(self) -> None:
        sibling = self.project.with_name("sibling 工作树")
        for argv in (("init", "-q", "-b", "main", str(self.project)),
                     ("-C", str(self.project), "worktree", "add", "--orphan", "-b", "sibling", str(sibling)),
                     ("init", "-q", "-b", "main", str(self.other))):
            result = subprocess.run(["git", *argv], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
        for session_id, cwd in (("sibling-session", sibling), ("unrelated-session", self.other)):
            write_jsonl(self.codex_home / "sessions" / f"{session_id}.jsonl", [
                {"type": "session_meta", "payload": {"id": session_id, "cwd": str(cwd), "source": "cli"}},
                codex_message("user", f"Work in {session_id}.", "2026-10-21T01:00:00Z"),
            ])
        self.assertEqual([row["id"] for row in self.listing()], ["sibling-session"])
        shown = self.run_digest("show", "sibling-session")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("user: Work in sibling-session.", shown.stdout)
        self.assertEqual(self.run_digest("show", "unrelated-session").returncode, 2)

    def link_project(self) -> Path:
        alias = self.project.with_name("linked-project")
        try:
            alias.symlink_to(self.project, target_is_directory=True)
        except OSError as exc:
            # Windows refuses symlinks without Developer Mode or the privilege (ERROR_PRIVILEGE_NOT_HELD).
            if getattr(exc, "winerror", None) != 1314:
                raise
            self.skipTest(f"directory symlinks are unavailable: {exc}")
        return alias

    def test_lists_sessions_recorded_through_a_directory_symlink(self) -> None:
        project = self.project
        alias = self.link_project()

        self.project = alias
        self.seed_claude()
        self.seed_codex()
        self.seed_kimi()
        self.project = project

        # Claude only discovers aliases supplied as the cwd or reported by Git.
        self.assertEqual([row["id"] for row in self.listing()], ["session_gggg7777", "cccc3333"])
        self.project = alias
        self.assertEqual([row["id"] for row in self.listing()], ["session_gggg7777", "cccc3333", "aaaa1111"])

    def test_lists_a_claude_session_stored_under_the_real_path_from_a_symlink(self) -> None:
        alias = self.link_project()
        self.project = Path(os.path.realpath(self.project))  # TEMP may be an 8.3 short path on Windows
        self.seed_claude()
        self.project = alias
        self.assertEqual([row["id"] for row in self.listing()], ["aaaa1111"])

    def test_a_claude_session_with_a_cwd_that_cannot_be_checked_is_not_listed(self) -> None:
        write_jsonl(self.claude_dir(self.project) / "ffff6666.jsonl", [
            {"type": "user", "message": {"role": "user", "content": "Malformed cwd."},
             "timestamp": "2026-10-20T01:00:00Z", "cwd": {"path": str(self.project)}, "entrypoint": "cli"},
        ])
        self.assertEqual(self.listing(), [])

    def test_a_path_that_cannot_be_resolved_matches_no_project(self) -> None:
        spec = importlib.util.spec_from_file_location("session_digest_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for error in (OSError("access denied"), ValueError("embedded null character")):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.object(module.os.path, "realpath", side_effect=error):
                self.assertIsNone(module.norm(self.project / "link" / ".."))

    def test_a_prunable_worktree_path_is_not_a_project_root(self) -> None:
        # A removed worktree's path may later belong to another project.
        gone = self.project.with_name("removed-worktree")
        for argv in (("init", "-q", "-b", "main", str(self.project)),
                     ("-C", str(self.project), "worktree", "add", "--orphan", "-b", "gone", str(gone))):
            result = subprocess.run(["git", *argv], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
        shutil.rmtree(gone)
        write_jsonl(self.codex_home / "sessions" / "reused-session.jsonl", [
            {"type": "session_meta", "payload": {"id": "reused-session", "cwd": str(gone), "source": "cli"}},
            codex_message("user", "Work in a reused directory.", "2026-10-21T01:00:00Z"),
        ])
        self.assertEqual(self.listing(), [])

    def test_bare_repository_directory_is_not_a_worktree_root(self) -> None:
        bare = self.project.with_name("bare.git")
        for argv in (("init", "-q", "--bare", str(bare)),
                     ("--git-dir", str(bare), "worktree", "add", "--orphan", "-b", "sibling", str(self.project))):
            result = subprocess.run(["git", *argv], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
        write_jsonl(self.codex_home / "sessions" / "bare-session.jsonl", [
            {"type": "session_meta", "payload": {"id": "bare-session", "cwd": str(bare), "source": "cli"}},
            codex_message("user", "Inspect the bare repository.", "2026-10-21T01:00:00Z"),
        ])
        self.assertEqual(self.listing(), [])

    def test_headless_sessions_are_optional_and_do_not_consume_the_default_limit(self) -> None:
        self.seed_codex()
        headless_claude = claude_line("user", "Claude review lane.", "2026-10-21T03:00:00Z", str(self.project),
                                    entrypoint="sdk-cli")
        write_jsonl(self.claude_dir(self.project) / "headless-claude.jsonl", [headless_claude])
        self.assertEqual([row["id"] for row in self.listing_with("--limit", "1")], ["cccc3333"])
        self.assertEqual([row["id"] for row in self.listing()], ["cccc3333"])
        included = self.listing_with("--include-headless")
        self.assertEqual([(row["id"], row["headless"]) for row in included],
                         [("headless-claude", True), ("dddd4444", True), ("cccc3333", False)])

    def test_unfiltered_limit_includes_active_session_with_older_mtime(self) -> None:
        directory = self.codex_home / "sessions"
        for name, stamp in (("active", "2026-10-21T03:00:00Z"), ("closed", "2026-10-21T02:00:00Z")):
            write_jsonl(directory / f"{name}.jsonl", [
                {"type": "session_meta", "payload": {"id": name, "cwd": str(self.project), "source": "cli"}},
                codex_message("user", f"Work in {name}.", stamp),
            ])
        older = datetime(2026, 10, 21, 1, tzinfo=timezone.utc).timestamp()
        os.utime(directory / "active.jsonl", (older, older))

        self.assertEqual([row["id"] for row in self.listing_with("--limit", "1")], ["active"])

    def test_show_finds_a_headless_session_by_id(self) -> None:
        self.seed_codex()
        shown = self.run_digest("show", "dddd4444")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("agent: No findings.", shown.stdout)

    def test_claude_timeline_starts_at_the_latest_summary_and_drops_tool_output(self) -> None:
        self.seed_claude()
        result = self.run_digest("show", "aaaa")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("summary: Summary: export done, docs pending.", out)
        self.assertIn("user: Now write the docs.", out)
        self.assertIn("agent: Docs written.", out)
        self.assertIn("3 earlier entries omitted", out)
        self.assertEqual(out.count('decision: The user answered: "Format?"="Markdown"'), 1)
        self.assertIn("decision: plan approved: C:\\plans\\docs.md", out)
        for noise in ("SECRET FILE BODY", "injected", "side task", "meta note", "ignore"):
            self.assertNotIn(noise, out)

    def test_all_keeps_each_turns_final_reply_only(self) -> None:
        self.seed_claude()
        out = self.run_digest("show", "aaaa", "--all").stdout
        self.assertIn("user: Add a CSV export.", out)
        self.assertIn("agent: Export added; tests pass.", out)
        self.assertNotIn("I will read the code first.", out)
        self.assertIn("user: /compact keep the plan", out)

    def test_codex_timeline_prefers_the_final_answer_and_skips_injected_context(self) -> None:
        self.seed_codex()
        out = self.run_digest("show", "cccc").stdout
        self.assertIn("user: Review the export.", out)
        self.assertIn("agent: One P2 finding.", out)
        for noise in ("Reading the diff.", "AGENTS.md", "environment_context", "TOOL NOISE"):
            self.assertNotIn(noise, out)

    def test_codex_compaction_starts_the_default_timeline_and_is_searchable(self) -> None:
        write_jsonl(self.codex_home / "sessions" / "rollout-compact.jsonl", [
            {"type": "session_meta", "payload": {"id": "compact", "cwd": str(self.project)}},
            codex_message("user", "Review the export.", "2026-10-21T01:00:00Z"),
            codex_message("assistant", "Export reviewed.", "2026-10-21T01:00:01Z", "final_answer"),
            {"type": "compacted", "timestamp": "2026-10-21T01:00:02Z",
             "payload": {"message": "Export approved, docs pending."}},
            codex_message("user", "Write the docs.", "2026-10-21T01:00:03Z"),
        ])
        shown = self.run_digest("show", "compact")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        summary = "[2026-10-21T01:00:02Z] summary: Export approved, docs pending."
        self.assertIn(summary, shown.stdout)
        self.assertIn("2 earlier entries omitted", shown.stdout)
        self.assertNotIn("Review the export.", shown.stdout)
        self.assertNotIn("Export reviewed.", shown.stdout)
        self.assertIn("user: Write the docs.", shown.stdout)
        full = self.run_digest("show", "compact", "--all").stdout
        self.assertLess(full.index("agent: Export reviewed."), full.index(summary))
        self.assertEqual([row["id"] for row in self.listing_with("--grep", "approved")], ["compact"])

    def test_codex_interrupted_turn_labels_commentary(self) -> None:
        write_jsonl(self.codex_home / "sessions" / "rollout-interrupted.jsonl", [
            {"type": "session_meta", "payload": {"id": "interrupted", "cwd": str(self.project)}},
            codex_message("user", "Review the export.", "2026-10-21T01:00:00Z"),
            codex_message("assistant", "Reading the diff.", "2026-10-21T01:00:01Z", "commentary"),
        ])
        shown = self.run_digest("show", "interrupted")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("agent (commentary): Reading the diff.", shown.stdout)
        self.assertNotIn("agent: Reading the diff.", shown.stdout)

    def test_kimi_timeline_starts_at_the_latest_summary_and_drops_internal_records(self) -> None:
        self.seed_kimi()
        result = self.run_digest("show", "session_g")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("# kimi session session_gggg7777", out)
        self.assertIn("summary: Summary: Kimi export done, docs pending.", out)
        self.assertIn("user: Now write the Kimi docs.", out)
        self.assertIn("user: Keep the header row.", out)
        self.assertIn("agent: Kimi docs written.", out)
        self.assertNotIn("user: Review the Kimi export.", out)
        for noise in ("KIMI SYSTEM PROMPT", "KIMI PRIVATE THOUGHT", "KIMI INJECTED CONTEXT", "KIMI TOOL NOISE",
                      "KIMI SKILL INSTRUCTIONS", "KIMI SKILL PREAMBLE", "Reading the Kimi diff."):
            self.assertNotIn(noise, out)

    def test_kimi_all_keeps_each_turns_final_reply_only(self) -> None:
        self.seed_kimi()
        out = self.run_digest("show", "session_g", "--all").stdout
        self.assertIn("user: Review the Kimi export.", out)
        self.assertIn("agent: One Kimi finding.", out)
        self.assertNotIn("Reading the Kimi diff.", out)
        self.assertNotIn("KIMI SKILL INSTRUCTIONS", out)
        self.assertNotIn("KIMI SKILL PREAMBLE", out)

    def test_long_messages_and_timelines_are_capped(self) -> None:
        cwd = str(self.project)
        records = []
        for turn in range(30):
            records.append(claude_line("user", f"question {turn} " + "x" * 3000, f"2026-10-20T01:{turn:02d}:00Z", cwd))
            records.append(claude_line("assistant", [{"type": "text", "text": f"answer {turn}"}], f"2026-10-20T01:{turn:02d}:30Z", cwd))
        write_jsonl(self.claude_dir(self.project) / "ffff6666.jsonl", records)
        out = self.run_digest("show", "ffff", "--max-chars", "200", "--budget", "3000").stdout
        self.assertLess(len(out), 4000)
        self.assertIn("answer 29", out)
        self.assertNotIn("question 0 ", out)
        self.assertIn("chars]", out)
        self.assertRegex(out, r"\(\d+ earlier entries omitted")

    def test_another_projects_session_cannot_be_shown(self) -> None:
        self.seed_claude()
        self.seed_codex()
        self.seed_kimi()
        for prefix in ("bbbb", "eeee", "hhhh"):
            result = self.run_digest("show", prefix)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Other project", result.stdout + result.stderr)

    def test_show_bypasses_global_scan_limit_and_list_reports_truncation(self) -> None:
        self.seed_codex()
        day = self.codex_home / "sessions" / "2026" / "10" / "22"
        for index in range(500):
            write_jsonl(day / f"rollout-other-{index}.jsonl", [
                {"type": "session_meta", "payload": {"id": f"other-{index}", "cwd": str(self.other), "source": "cli"}},
                codex_message("user", "Other project private text", f"2026-10-22T{index // 60:02d}:{index % 60:02d}:00Z"),
            ])
        shown = self.run_digest("show", "cccc")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("agent: One P2 finding.", shown.stdout)
        listed = self.run_digest("list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("truncated: true", listed.stderr)
        self.assertNotIn("Other project private text", listed.stdout + listed.stderr)
        write_jsonl(day / "rollout-recent.jsonl", [
            {"type": "session_meta", "payload": {"id": "recent", "cwd": str(self.project), "source": "cli"}},
            codex_message("user", "Recent project work.", "2026-10-22T09:00:00Z"),
        ])
        enough = self.run_digest("list", "--limit", "1")
        self.assertEqual(enough.returncode, 0, enough.stderr)
        self.assertEqual(len(json.loads(enough.stdout)), 1)
        self.assertNotIn("truncated", enough.stderr)

    def listing_with(self, *args: str) -> list[dict]:
        result = self.run_digest("list", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_since_drops_sessions_not_updated_in_the_window(self) -> None:
        cwd = str(self.project)
        now = datetime.now(timezone.utc)
        for name, days in (("recent11", 1), ("stale222", 20)):
            stamp = (now - timedelta(days=days)).isoformat().replace("+00:00", "Z")
            write_jsonl(self.claude_dir(self.project) / f"{name}.jsonl", [claude_line("user", f"work {name}", stamp, cwd)])
        self.assertEqual([row["id"] for row in self.listing_with("--since", "7")], ["recent11"])
        self.assertEqual(len(self.listing_with("--since", "30")), 2)

    def test_grep_matches_user_words_summaries_and_titles_but_not_agent_replies(self) -> None:
        self.seed_claude()
        self.seed_codex()
        self.seed_kimi()
        rows = self.listing_with("--grep", "csv|kimi DOCS")
        self.assertEqual([row["id"] for row in rows], ["session_gggg7777", "aaaa1111"])
        self.assertEqual(rows[1]["match"], "Add a CSV export.")
        self.assertEqual(rows[1]["matched"], 1)
        self.assertEqual([row["id"] for row in self.listing_with("--grep", "docs pending")], ["session_gggg7777", "aaaa1111"])
        self.assertEqual([row["id"] for row in self.listing_with("--grep", "add-export")], ["aaaa1111"])
        self.assertEqual(self.listing_with("--grep", "P2 finding"), [])
        self.assertNotIn("matched", self.listing()[0])

    def test_grep_searches_past_sessions_that_an_unfiltered_limit_would_stop_at(self) -> None:
        self.seed_codex()
        self.assertEqual([row["id"] for row in self.listing_with("--limit", "1", "--grep", "review the export")], ["cccc3333"])

    def test_invalid_grep_pattern_fails_with_exit_2(self) -> None:
        result = self.run_digest("list", "--grep", "(")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid --grep pattern", result.stderr)

    def test_missing_client_homes_give_an_empty_list(self) -> None:
        self.assertEqual(self.listing(), [])


if __name__ == "__main__":
    unittest.main()
