#!/usr/bin/env python3
"""Tests for agent_run.py and the bundled adapters against a fake CLI; no model is called."""

from __future__ import annotations

import argparse
import contextlib
import copy
import io
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "agent_run.py"
FIXTURES = HERE / "fixtures"
PROMPT = 'Check "this"; rm -rf / & $(whoami) `id` 中文提示 %PATH%\nsecond line\n'

spec = importlib.util.spec_from_file_location("agent_run", SCRIPT)
agent_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_run)
BUNDLED = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(agent_run.BUNDLED_ADAPTERS.glob("*.json"))}

# How each bundled adapter's CLI prints events; the fake CLI below speaks each dialect.
DIALECT = {
    "codex": "codex", "claude": "claude", "qwen": "claude", "grok": "claude", "cursor": "claude",
    "pi": "pi", "gemini": "gemini", "opencode": "opencode",
    "copilot": "copilot", "aider": "text", "cline": "cline", "goose": "goose",
}

# FAKE_DIALECT picks the event format, FAKE_MODE the behavior; FAKE_LOG receives argv, prompt, and env per call.
FAKE = textwrap.dedent(
    r'''
    import json, os, sys, time, subprocess
    sys.stdout.reconfigure(encoding="utf-8")  # real CLIs emit UTF-8 regardless of the console code page
    dialect, mode, argv = os.environ["FAKE_DIALECT"], os.environ.get("FAKE_MODE", "ok"), sys.argv[1:]
    cli = os.environ.get("FAKE_CLI", "claude" if dialect == "claude" else dialect)
    flags = {
        "codex": "-c --config --json --sandbox --cd --model --skip-git-repo-check",
        "claude": "-p --print --output-format --verbose --permission-mode --session-id --resume --model --effort --name",
        "pi": "-p --print --mode --tools --session-id --session --model --no-mcp --no-extensions --thinking --name",
        "qwen": "-o --output-format --approval-mode --session-id --resume --model --prompt-interactive --allowed-tools",
        "grok": "-s --session-id --prompt-file --output-format --no-subagents --permission-mode --resume --model --reasoning-effort "
                "--disallowed-tools --allow",
        "cursor": "-p --print --output-format --mode --sandbox --trust --resume --model",
        "gemini": "-o --output-format --approval-mode --resume --model",
        "opencode": "--format --session --model --title --standalone --agent",
        "copilot": "--output-format --available-tools --deny-tool --allow-tool --session-id --model --no-auto-update",
        "cline": "--json --plan --model",
        "goose": "--instructions --output-format --no-session --model",
        "aider": "--message-file --chat-mode --model --no-auto-commits --no-dirty-commits --no-auto-lint --no-auto-test "
                 "--no-suggest-shell-commands --no-gitignore --no-check-update --no-show-release-notes --no-pretty "
                 "--input-history-file --chat-history-file",
    }
    FLAGS = flags.get(cli, flags["claude"])
    if argv == ["--version"]:
        print("fake 9.9.9"); sys.exit(0)
    if "--help" in argv:
        if cli == "codex" and argv not in (["exec", "--help"], ["exec", "resume", "--help"]):
            sys.exit(2)
        if cli in ("opencode", "goose") and argv != ["run", "--help"]:
            sys.exit(2)
        print("" if mode == "nohelp" else FLAGS); sys.exit(9 if mode == "badhelp" else 0)
    if "--fake-interactive" in argv:
        with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
            log.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "interactive": True}, ensure_ascii=False) + "\n")
        if report := os.environ.get("FAKE_REPORT"):
            with open(report, "wb") as handle:
                handle.write(bytes.fromhex(os.environ["FAKE_REPORT_HEX"]))
            if mode == "stale":
                os.utime(report, (946684800, 946684800))
        if mode == "hold-open":
            sys.stdin.readline()
        sys.exit(4 if mode == "fail" else 0)
    for token in argv:
        if token.startswith("-") and token != "-" and token.split("=", 1)[0] not in FLAGS.split():
            sys.stderr.write("unknown option: " + token); sys.exit(2)
    choices = {"--sandbox": ("read-only", "workspace-write", "enabled"), "--permission-mode": ("plan", "acceptEdits"),
               "--approval-mode": ("plan", "auto-edit"), "--chat-mode": ("ask", "code")}
    for flag, allowed in choices.items():
        if flag in argv and argv[argv.index(flag) + 1] not in allowed:
            sys.stderr.write("invalid value: " + flag); sys.exit(2)
    if mode == "unread":
        time.sleep(120)
    if "--prompt-file" in argv or "--message-file" in argv:
        flag = "--prompt-file" if "--prompt-file" in argv else "--message-file"
        prompt = open(argv[argv.index(flag) + 1], encoding="utf-8").read()
    else:
        prompt = sys.stdin.buffer.read().decode("utf-8")
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"argv": argv, "prompt": prompt, "cwd": os.getcwd(), "pwd": os.environ.get("PWD"),
                              "opencode_config": os.environ.get("OPENCODE_CONFIG_CONTENT"),
                              "goose_mode": os.environ.get("GOOSE_MODE")}, ensure_ascii=False) + "\n")
    def emit(event):
        print(json.dumps(event, ensure_ascii=False), flush=True)
    def after(*flags):
        for flag in flags:
            if flag in argv:
                return argv[argv.index(flag) + 1]
        return None
    reply = "done: " + prompt.splitlines()[0]
    if dialect == "text":
        print(reply); sys.exit(0)
    if dialect == "codex":
        session = argv[-2] if "resume" in argv else "thread-1"  # resume argv ends with <id> -
        emit({"type": "thread.started", "thread_id": session})
    elif dialect == "claude":
        session = after("--session-id", "-s", "--resume") or "chat-1"
        emit({"type": "system", "subtype": "init", "session_id": session})
    elif dialect == "pi":
        session = after("--session-id")
        emit({"type": "session", "id": session})
        emit({"type": "message_end", "message": {"role": "user", "content": [{"type": "text", "text": prompt}]}})
        emit({"type": "tool_execution_start", "toolName": "read", "args": {"path": "README.md"}})
    elif dialect == "gemini":
        session = after("--resume") or "gem-1"
        emit({"type": "init", "session_id": session})
    elif dialect == "opencode":
        session = after("--session") or "ses_1"
        emit({"type": "step_start", "sessionID": session})
    elif dialect == "copilot":
        session = after("--session-id")
        emit({"type": "session.start", "data": {"sessionId": session}})
    if mode == "tree":
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        open(os.environ["FAKE_CHILD_PID"], "w").write(str(child.pid))
    if mode in ("hang", "tree"):
        time.sleep(120)
    if mode == "slow":
        time.sleep(3)
    if mode == "malformed":
        print("not json {", flush=True); sys.exit(0)
    if mode == "fail":
        sys.stderr.write("auth failed\n"); sys.exit(4)
    if mode == "codex-error":
        emit({"type": "turn.failed", "error": {"message": "upstream error with fixture-private-value"}})
        sys.exit(1)
    if mode in ("grok-model-error", "grok-approval-error", "grok-execution-error"):
        error = {
            "grok-model-error": "Couldn't set model 'grok-4.7': unknown model id",
            "grok-approval-error": "cancelled",
            "grok-execution-error": "upstream request failed: Authorization: Bearer fixture-secret",
        }[mode]
        if mode == "grok-approval-error":
            sys.stderr.write("permission required: Fetch: https://example.test/?token=fixture-secret "
                             "was not run, as a headless run cannot ask for approval\n")
        emit({"type": "result", "is_error": True, "errors": [error], "session_id": session})
        sys.exit(0 if mode == "grok-approval-error" else 1)
    if dialect == "codex":
        emit({"type": "item.completed", "item": {"type": "agent_message", "text": reply}})
        emit({"type": "turn.completed"})
    elif dialect == "claude":
        emit({"type": "assistant", "session_id": session, "message": {"content": [{"type": "text", "text": reply}]}})
        emit({"type": "result", "subtype": "success", "is_error": False, "result": reply, "session_id": session})
    elif dialect == "pi":
        emit({"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}})
    elif dialect == "gemini":
        half = len(reply) // 2
        emit({"type": "message", "role": "assistant", "content": reply[:half], "delta": True})
        emit({"type": "message", "role": "assistant", "content": reply[half:], "delta": True})
        emit({"type": "result", "status": "success"})
    elif dialect == "opencode":
        emit({"type": "text", "sessionID": session, "part": {"type": "text", "text": reply}})
        emit({"type": "step_finish", "sessionID": session})
    elif dialect == "copilot":
        emit({"type": "assistant.message", "data": {"content": reply}})
        emit({"type": "session.idle", "data": {}})
    elif dialect == "cline":
        emit({"type": "run_result", "finishReason": "completed", "text": reply})
    elif dialect == "goose":
        emit({"type": "message", "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]}})
        emit({"type": "complete", "total_tokens": 1})
    if mode == "linger":
        time.sleep(120)
    '''
)


class Harness(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "运行 目录"
        self.cwd = root / "工作 区"
        self.cwd.mkdir(parents=True)
        self.runs = root / "runs"
        self.user_adapters = root / "adapters"
        self.fake = root / "fake_cli.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.log = root / "fake.log"
        self.prompt = root / "提示.md"
        self.prompt.write_text(PROMPT, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def env(self, dialect: str, mode: str = "ok") -> dict:
        env = {**os.environ, "FAKE_DIALECT": dialect, "FAKE_MODE": mode, "FAKE_LOG": str(self.log)}
        env["RUMO_AGENT_ADAPTERS_DIR"] = str(self.user_adapters)
        env.pop("RUMO_AGENT_RUNS_DIR", None)
        env["ProgramData"] = str(Path(self.tmp.name) / "program-data")
        return env

    def run_script(self, *args: str, dialect: str = "codex", mode: str = "ok", env: dict | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
        if args and args[0] in ("start", "resume") and "--window" not in args:
            args = (*args, "--no-window")
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], env=env or self.env(dialect, mode), cwd=cwd, capture_output=True, timeout=120,
        )

    def start(self, cli: str = "codex", mode: str = "ok", access: str = "read-only", *extra: str) -> subprocess.CompletedProcess:
        return self.run_script(
            "start", cli, "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access", access,
            "--executable", str(self.fake), "--runs-dir", str(self.runs), *extra,
            env={**self.env(DIALECT.get(cli, "claude"), mode), "FAKE_CLI": cli},
        )

    def resume(self, run_id: str, cli: str = "codex") -> subprocess.CompletedProcess:
        return self.run_script("resume", run_id, "--prompt-file", str(self.prompt), "--runs-dir", str(self.runs),
                               env={**self.env(DIALECT.get(cli, "claude")), "FAKE_CLI": cli})

    def calls(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def only_run(self) -> Path:
        runs = list(self.runs.iterdir())
        self.assertEqual(len(runs), 1)
        return runs[0]

    def meta(self, run_dir: Path) -> dict:
        return json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))

    def write_adapter(self, adapter: dict) -> None:
        self.user_adapters.mkdir(exist_ok=True)
        (self.user_adapters / f"{adapter['name']}.json").write_text(json.dumps(adapter), encoding="utf-8")


class BundledAdapterTest(unittest.TestCase):
    def test_every_bundled_adapter_is_valid_and_offers_read_only(self) -> None:
        self.assertEqual(set(BUNDLED), set(DIALECT))
        for name, adapter in BUNDLED.items():
            with self.subTest(cli=name):
                self.assertEqual(agent_run.validate_adapter(adapter), [])
                self.assertIn("read-only", adapter["access"])
                self.assertIn(adapter["prompt"], ("stdin", "file"))

    def test_unverified_status_is_not_promoted_when_development_is_declared(self) -> None:
        for name, adapter in BUNDLED.items():
            if adapter.get("verified") is None:
                with self.subTest(cli=name):
                    self.assertIn("read-only", adapter["access"])
                    if name in ("copilot", "aider", "cline", "goose", "opencode"):
                        self.assertIn("native-write", adapter["access"])

    def test_documented_adapters_offer_distinct_development_modes(self) -> None:
        for name in ("copilot", "aider", "cline", "goose", "opencode"):
            with self.subTest(cli=name):
                adapter = BUNDLED[name]
                ro = agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md")
                rw = agent_run.render(adapter, "start", "native-write", "/w", None, "sid", "/p.md")
                self.assertNotEqual((ro, adapter.get("access_env", {}).get("read-only")),
                                    (rw, adapter.get("access_env", {}).get("native-write")))
                if name != "opencode":
                    self.assertIsNone(adapter["verified"])
                self.assertIn("https://", adapter["notes"])

    def test_access_levels_render_each_cli_limit(self) -> None:
        for cli, access, expected in (
            ("codex", "read-only", ["--sandbox", "read-only"]),
            ("codex", "workspace-write", ["--sandbox", "workspace-write"]),
            ("claude", "read-only", ["--permission-mode", "plan"]),
            ("claude", "workspace-write", ["--permission-mode", "acceptEdits"]),
            ("pi", "read-only", ["--tools", "read,grep,find,ls"]),
            ("pi", "native-write", ["--tools", "read,grep,find,ls,edit,write"]),
            ("qwen", "read-only", ["--approval-mode", "plan", "--allowed-tools", "web_fetch"]),
            ("qwen", "native-write", ["--approval-mode", "auto-edit", "--allowed-tools", "web_fetch"]),
            ("grok", "read-only", ["--permission-mode", "plan", "--disallowed-tools", "run_terminal_command",
                                   "--allow", "WebFetch"]),
            ("cursor", "read-only", ["--mode", "ask", "--sandbox", "enabled"]),
            ("gemini", "read-only", ["--approval-mode", "plan"]),
        ):
            with self.subTest(cli=cli, access=access):
                argv = agent_run.render(BUNDLED[cli], "start", access, "/w", None, "sid", "/p.md")
                index = argv.index(expected[0])
                self.assertEqual(argv[index:index + len(expected)], expected)

    def test_levels_an_adapter_does_not_offer_are_refused(self) -> None:
        for cli in ("grok", "cursor", "gemini", "opencode", "qwen"):
            with self.subTest(cli=cli), self.assertRaises(agent_run.Refused):
                agent_run.render(BUNDLED[cli], "start", "workspace-write", "/w", None, "sid", "/p.md")

    def test_model_flag_appears_only_when_a_model_is_named(self) -> None:
        for name, adapter in BUNDLED.items():
            with self.subTest(cli=name):
                without = agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md")
                named = agent_run.render(adapter, "start", "read-only", "/w", "provider/m-1", "sid", "/p.md")
                self.assertNotIn("provider/m-1", without)
                self.assertIn("provider/m-1", named)

    def test_effort_flag_appears_only_when_an_offered_effort_is_named(self) -> None:
        for name, adapter in BUNDLED.items():
            with self.subTest(cli=name):
                without = agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md")
                if not adapter.get("efforts"):
                    with self.assertRaises(agent_run.Refused):
                        agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md", effort="high")
                    continue
                named = agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md", effort="high")
                self.assertEqual(len(named) - len(without), len(adapter["effort"]))
                self.assertTrue(any("high" in token for token in named))
                with self.assertRaises(agent_run.Refused):
                    agent_run.render(adapter, "start", "read-only", "/w", None, "sid", "/p.md", effort="turbo")

    def test_codex_resume_keeps_the_sandbox_level(self) -> None:
        argv = agent_run.render(BUNDLED["codex"], "resume", "read-only", "/w", None, "thread-1", None)
        self.assertIn('sandbox_mode="read-only"', argv)
        self.assertEqual(argv[-2:], ["thread-1", "-"])

    def test_codex_runs_outside_a_git_repository_on_both_turns(self) -> None:
        for kind in ("start", "resume"):
            argv = agent_run.render(BUNDLED["codex"], kind, "read-only", "/w", None, "thread-1", None)
            self.assertIn("--skip-git-repo-check", argv)

    def test_pi_disables_mcp_and_extensions_on_both_turns(self) -> None:
        for kind in ("start", "resume"):
            argv = agent_run.render(BUNDLED["pi"], kind, "read-only", "/w", None, "sid", None)
            self.assertIn("--no-mcp", argv)
            self.assertIn("--no-extensions", argv)

    def test_access_environment_only_changes_the_child(self) -> None:
        adapter = BUNDLED["goose"]
        with patch.dict(os.environ, {"GOOSE_MODE": "auto"}):
            self.assertEqual(agent_run.child_environment(adapter, "read-only", ".")["GOOSE_MODE"], "chat")
            self.assertEqual(agent_run.child_environment(adapter, "native-write", ".")["GOOSE_MODE"], "approve")
            self.assertEqual(os.environ["GOOSE_MODE"], "auto")

    def test_opencode_read_only_comes_from_a_deny_by_default_config(self) -> None:
        config = json.loads(BUNDLED["opencode"]["env"]["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["permission"]["*"], "deny")
        self.assertEqual(config["share"], "disabled")
        self.assertNotIn("edit", config["permission"])
        self.assertNotIn("shell", config["permission"])
        # Read-only research may fetch web pages without approval at either level. websearch stays denied: on
        # 2.2.2 its first use asks a question a headless run cannot answer, which fails the whole turn.
        for permission in (config["permission"], config["agent"]["build"]["permission"]):
            self.assertEqual(permission["webfetch"], "allow")
            self.assertNotIn("websearch", permission)

    def test_opencode_native_write_only_adds_edit_permission(self) -> None:
        adapter = BUNDLED["opencode"]
        config = json.loads(agent_run.child_environment(adapter, "native-write", ".")["OPENCODE_CONFIG_CONTENT"])
        readonly = json.loads(adapter["env"]["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(config["permission"].pop("edit", None), "allow")
        self.assertEqual(config["agent"]["build"]["permission"].pop("edit", None), "allow")
        self.assertEqual(config, readonly)
        self.assertEqual(config["permission"].get("bash", config["permission"]["*"]), "deny")
        self.assertEqual(agent_run.validate_adapter(adapter), [])

    def test_opencode_start_and_resume_require_standalone(self) -> None:
        adapter = BUNDLED["opencode"]
        for kind in ("start", "resume"):
            for access in ("read-only", "native-write"):
                with self.subTest(kind=kind, access=access):
                    argv = agent_run.render(adapter, kind, access, "/w", None, "sid", None)
                    self.assertIn("--standalone", argv)
                    self.assertNotIn("--auto", argv)
        self.assertIn("--standalone", adapter["help"][0]["flags"])

    def test_opencode_models_use_provider_and_model_groups(self) -> None:
        import re
        models = BUNDLED["opencode"]["models"]
        self.assertEqual(models["args"], ["models"])
        self.assertEqual(models["format"], "text")
        match = re.fullmatch(models["pattern"], "deepseek/deepseek-v4-pro")
        self.assertIsNotNone(match)
        self.assertEqual(models["id"].format(**match.groupdict()), "deepseek/deepseek-v4-pro")


class ParserFixtureTest(unittest.TestCase):
    """qwen and grok-error come from live runs; the others are constructed from each CLI's known or documented format."""

    CASES = (
        ("codex", "codex.jsonl", None, {"session": "thread-abc", "final": "final answer", "error": None}),
        ("codex", "codex-failed.jsonl", None, {"session": "thread-abc", "final": None, "error": "usage limit reached"}),
        ("claude", "claude.jsonl", "pre", {"session": "pre", "final": "final answer", "error": None}),
        ("pi", "pi.jsonl", "pre", {"session": "pre", "final": "final answer", "error": None}),
        ("qwen", "qwen.jsonl", "pre", {"session": "pre", "final": "OK", "error": None}),
        ("cursor", "cursor.jsonl", None, {"session": "chat-1", "final": "final answer", "error": None}),
        ("gemini", "gemini.jsonl", None, {"session": "gem-1", "final": "final answer", "error": None}),
        ("opencode", "opencode.jsonl", None, {"session": "ses_1", "final": "final answer", "error": None}),
        ("copilot", "copilot.jsonl", "pre", {"session": "pre", "final": "final answer", "error": None}),
        ("cline", "cline.jsonl", None, {"session": None, "final": "final answer", "error": None}),
        ("goose", "goose.jsonl", None, {"session": None, "final": "final answer", "error": None}),
    )

    def events(self, name: str) -> list[dict]:
        return [json.loads(line) for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines()]

    def test_fixtures_parse_to_the_expected_reply_session_and_error(self) -> None:
        for cli, fixture, preassigned, expected in self.CASES:
            with self.subTest(cli=cli, fixture=fixture):
                self.assertEqual(agent_run.parse_output(BUNDLED[cli], self.events(fixture), "", preassigned), expected)

    def test_codex_completed_turn_after_reconnect_keeps_final_answer(self) -> None:
        events = [
            {"type": "error", "message": "Reconnecting to the stream"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "final answer"}},
            {"type": "turn.completed"},
        ]
        parsed = agent_run.parse_output(BUNDLED["codex"], events, "", None)
        self.assertEqual(parsed["final"], "final answer")
        self.assertIsNone(parsed["error"])

    def test_grok_unauthenticated_run_reports_the_error(self) -> None:
        parsed = agent_run.parse_output(BUNDLED["grok"], self.events("grok-error.jsonl"), "", "pre")
        self.assertIsNone(parsed["final"])
        self.assertIn("Not signed in", parsed["error"])

    def test_aider_text_fixture(self) -> None:
        text = (FIXTURES / "aider.txt").read_text(encoding="utf-8")
        self.assertEqual(agent_run.parse_output(BUNDLED["aider"], [], text, None),
                         {"session": None, "final": "final answer", "error": None})

    def test_new_dialects_report_errors_instead_of_partial_success(self) -> None:
        for cli, error in (
            ("copilot", {"type": "session.error", "data": {"message": "denied"}}),
            ("cline", {"type": "run_aborted", "reason": "denied"}),
            ("goose", {"type": "error", "error": "denied"}),
        ):
            with self.subTest(cli=cli):
                parsed = agent_run.parse_output(BUNDLED[cli], [*self.events(f"{cli}.jsonl"), error], "", "pre")
                self.assertEqual(parsed["error"], "denied")


class RunTest(Harness):
    def test_development_levels_reach_the_child_without_promoting_verification(self) -> None:
        for cli in ("copilot", "aider", "cline", "goose"):
            with self.subTest(cli=cli):
                self.runs = self.runs.with_name(f"dev-{cli}")
                self.log.unlink(missing_ok=True)
                result = self.start(cli, "ok", "native-write")
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                info = json.loads(result.stdout)
                self.assertEqual(info["access"], "native-write")
                self.assertIsNone(info["verified"])
                self.assertEqual(self.calls()[0]["prompt"], PROMPT)
                self.assertNotIn(PROMPT.splitlines()[0], " ".join(self.calls()[0]["argv"]))
                if cli == "goose":
                    self.assertEqual(self.calls()[0]["goose_mode"], "approve")

    def test_timeout_covers_a_child_that_never_reads_a_large_prompt(self) -> None:
        self.prompt.write_bytes(("中文" * 500000).encode("utf-8"))
        result = self.start("codex", "unread", "read-only", "--timeout", "0.4")
        self.assertEqual(result.returncode, 3, result.stderr.decode("utf-8", "replace"))
        info = json.loads(result.stdout)
        turn = self.meta(self.runs / info["run_id"])["turns"][0]
        self.assertFalse(agent_run.owned_and_alive(turn))

    def test_invalid_timeout_refuses_before_creating_a_run(self) -> None:
        for value in ("nan", "inf", "0", "-1"):
            with self.subTest(value=value):
                result = self.start("codex", "ok", "read-only", "--timeout", value)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(self.runs.exists())

    def test_cli_that_lingers_after_its_end_event_is_stopped_and_counts_as_finished(self) -> None:
        args = argparse.Namespace(cli="grok", cwd=str(self.cwd), prompt_file=str(self.prompt), access="read-only", model=None,
                                  effort=None, timeout=None, executable=str(self.fake), runs_dir=str(self.runs), detach=False,
                                  window=False)
        with patch.dict(os.environ, {**self.env("claude", "linger"), "FAKE_CLI": "grok"}), \
                patch.object(agent_run, "END_GRACE", 1), contextlib.redirect_stdout(io.StringIO()):
            started = time.monotonic()
            code = agent_run.cmd_start(args)
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - started, 60)
        turn = self.meta(self.only_run())["turns"][0]
        self.assertEqual(turn["state"], "exited")
        self.assertTrue(turn["stopped_after_end"])
        self.assertTrue((self.only_run() / "turns/1/final.md").is_file())

    def test_end_rule_must_be_a_nonempty_match(self) -> None:
        for end in ({}, {"match": {}}, {"match": {"": "result"}}, ["result"]):
            with self.subTest(end=end):
                adapter = copy.deepcopy(BUNDLED["grok"])
                adapter["output"]["end"] = end
                self.assertIn("output.end must be a nonempty match rule", agent_run.validate_adapter(adapter))

    def test_records_and_markdown_are_utf8_lf(self) -> None:
        result = self.start("grok")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        root = self.only_run()
        for name in ("meta.json", "turns/1/prompt.md", "turns/1/final.md"):
            raw = (root / name).read_bytes()
            self.assertNotIn(b"\r\n", raw)
            raw.decode("utf-8")

    def test_timeout_stops_descendants_as_well_as_the_cli(self) -> None:
        pid_file = self.log.with_suffix(".pid")
        env = {**self.env("codex", "tree"), "FAKE_CLI": "codex", "FAKE_CHILD_PID": str(pid_file)}
        result = self.run_script(
            "start", "codex", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access", "read-only",
            "--executable", str(self.fake), "--runs-dir", str(self.runs), "--timeout", "1", env=env,
        )
        self.assertEqual(result.returncode, 3, result.stderr.decode("utf-8", "replace"))
        self.assertTrue(pid_file.is_file(), "fake CLI did not create its descendant")
        pid = int(pid_file.read_text())
        self.assertIsNone(agent_run.start_marker(pid), "descendant outlived the timeout")

    def test_concurrent_record_commands_preserve_every_outcome(self) -> None:
        info = json.loads(self.start().stdout)
        children = [subprocess.Popen(
            [sys.executable, str(SCRIPT), "record", info["run_id"], "--outcome", "note", "--note", str(n),
             "--runs-dir", str(self.runs)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) for n in range(8)]
        results = [child.communicate(timeout=30) for child in children]
        for child, (out, err) in zip(children, results):
            self.assertEqual(child.returncode, 0, err.decode("utf-8", "replace"))
            self.assertIn("outcomes", json.loads(out))
        outcomes = self.meta(self.only_run())["outcomes"]
        self.assertCountEqual([row["note"] for row in outcomes], [str(n) for n in range(8)])

    def test_resume_validates_the_saved_adapter_without_replacing_it(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        meta["adapter"]["start"].append("--yolo")
        agent_run.write_json(root / "meta.json", meta)
        result = self.resume(info["run_id"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("recorded adapter is invalid", result.stderr.decode("utf-8"))
        self.assertEqual(len(self.calls()), 1)

    def test_a_new_adapter_file_does_not_change_a_saved_run(self) -> None:
        info = json.loads(self.start().stdout)
        adapter = copy.deepcopy(BUNDLED["codex"])
        adapter["start"].append("--yolo")
        self.write_adapter(adapter)
        result = self.resume(info["run_id"])
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertNotIn("--yolo", self.calls()[1]["argv"])

    def test_failed_stop_does_not_claim_cancellation(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        marker = agent_run.start_marker(os.getpid())
        self.assertIsNotNone(marker)
        meta["turns"][0].update(state="launched", pid=os.getpid(), pid_started=marker)
        agent_run.write_json(root / "meta.json", meta)
        args = argparse.Namespace(run_id=info["run_id"], runs_dir=str(self.runs))
        with patch.object(agent_run, "stop_tree", side_effect=agent_run.Refused("test stop failed")):
            with self.assertRaises(agent_run.Refused):
                agent_run.cmd_cancel(args)
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "launched")
        self.assertIn("test stop failed", turn["cancel_error"])
        self.assertTrue(agent_run.owned_and_alive(turn))

    def test_stale_cancelling_record_can_be_reconciled(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        # A valid PID occupied by a different strong identity proves this recorded process is gone.
        meta["turns"][0].update(state="cancelling", pid=os.getpid(), pid_started=agent_run.start_marker(os.getpid()) + "1")
        agent_run.write_json(root / "meta.json", meta)
        result = self.run_script("cancel", info["run_id"], "--runs-dir", str(self.runs))
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.meta(root)["turns"][0]["state"], "abandoned")

    def test_relative_runs_directory_is_made_absolute_for_prompt_files(self) -> None:
        self.runs = self.cwd.parent / "relative-runs"
        result = self.run_script(
            "start", "grok", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access", "read-only",
            "--executable", str(self.fake), "--runs-dir", "relative-runs",
            env={**self.env("claude"), "FAKE_CLI": "grok"}, cwd=self.cwd.parent,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.calls()[0]["prompt"], PROMPT)

    def test_effort_is_recorded_and_reused_on_resume(self) -> None:
        first = self.start("codex", "ok", "read-only", "--effort", "high")
        self.assertEqual(first.returncode, 0, first.stderr.decode("utf-8", "replace"))
        summary = json.loads(first.stdout)
        self.assertEqual(summary["effort"], "high")
        self.assertEqual(self.resume(summary["run_id"]).returncode, 0)
        for call in self.calls():
            self.assertIn('model_reasoning_effort="high"', call["argv"])
        refused = self.start("codex", "ok", "read-only", "--effort", "turbo")
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(len(list(self.runs.iterdir())), 1)

    def test_each_bundled_adapter_runs_and_resumes_where_supported(self) -> None:
        for cli in sorted(BUNDLED):
            with self.subTest(cli=cli):
                self.runs = self.runs.with_name(f"runs-{cli}")
                self.log.unlink(missing_ok=True)
                first = self.start(cli)
                if BUNDLED[cli].get("disabled_reason"):
                    self.assertEqual(first.returncode, 2)
                    self.assertIn(BUNDLED[cli]["disabled_reason"], first.stderr.decode())
                    self.assertFalse(self.log.exists())
                    self.assertFalse(self.runs.exists())
                    continue
                self.assertEqual(first.returncode, 0, first.stderr.decode("utf-8", "replace"))
                summary = json.loads(first.stdout)
                self.assertEqual(summary["state"], "exited")
                self.assertEqual(Path(summary["final_file"]).read_text(encoding="utf-8"), "done: " + PROMPT.splitlines()[0])
                if cli == "goose":
                    self.assertEqual(self.calls()[0]["goose_mode"], "chat")
                if BUNDLED[cli]["session"]["source"] == "none":
                    self.assertIsNone(summary["session_id"])
                    self.assertEqual(self.resume(summary["run_id"], cli).returncode, 2)
                    self.assertEqual(self.calls()[0]["prompt"], PROMPT)
                    continue
                self.assertTrue(summary["session_id"])
                self.assertEqual(summary["interactive_resume"]["cwd"], str(self.cwd.resolve()))

                second = self.resume(summary["run_id"], cli)
                self.assertEqual(second.returncode, 0, second.stderr.decode("utf-8", "replace"))
                self.assertEqual(json.loads(second.stdout)["turn"], 2)
                self.assertEqual(json.loads(second.stdout)["session_id"], summary["session_id"])

                calls = self.calls()
                self.assertEqual(len(calls), 2)
                for call in calls:
                    self.assertEqual(call["prompt"], PROMPT)
                    self.assertNotIn(PROMPT.splitlines()[0], " ".join(call["argv"]))
                    self.assertEqual(Path(call["cwd"]).resolve(), self.cwd.resolve())
                    # OpenCode takes its project directory from PWD, which the caller's shell may have set elsewhere.
                    self.assertEqual(Path(call["pwd"]).resolve(), self.cwd.resolve())
                    self.assertEqual(call["opencode_config"] is not None, cli == "opencode")
                self.assertIn(summary["session_id"], calls[1]["argv"])

    def test_show_prints_the_command_without_running_it(self) -> None:
        result = self.run_script("show", "grok", "--access", "read-only", "--runs-dir", str(self.runs))
        self.assertEqual(result.returncode, 0)
        shown = json.loads(result.stdout)
        self.assertEqual(shown["start"][0], "grok")
        self.assertIn("--prompt-file", shown["start"])
        self.assertFalse(self.log.exists())
        refused = self.run_script("show", "cursor", "--access", "workspace-write", "--runs-dir", str(self.runs))
        self.assertEqual(refused.returncode, 2)

    def test_list_marks_source_verification_and_levels(self) -> None:
        rows = {row["cli"]: row for row in json.loads(self.run_script("list", "--runs-dir", str(self.runs)).stdout)}
        self.assertEqual(rows["qwen"]["verified"]["live_run"], True)
        self.assertIsNone(rows["cursor"]["verified"])
        self.assertEqual(rows["cursor"]["access"], ["read-only"])
        for row in rows.values():
            self.assertEqual(row["usable"], not bool(BUNDLED[row["cli"]].get("disabled_reason")))

    def test_missing_cli_or_flag_refuses_before_creating_a_run(self) -> None:
        missing = self.run_script(
            "start", "codex", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access", "read-only",
            "--executable", str(self.cwd / "absent.exe"), "--runs-dir", str(self.runs),
        )
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(self.start("codex", "nohelp").returncode, 2)
        self.assertFalse(self.runs.exists())
        check = self.run_script("check", "claude", "--executable", str(self.fake), dialect="claude", mode="nohelp")
        self.assertEqual(check.returncode, 2)
        self.assertIn("--session-id", check.stdout.decode("utf-8"))

    def test_unknown_cli_and_unoffered_level_are_refused(self) -> None:
        self.assertEqual(self.start("no-such-cli").returncode, 2)
        self.assertEqual(self.start("grok", "ok", "workspace-write").returncode, 2)
        self.assertEqual(self.start("codex", "ok", "danger-full-access").returncode, 2)
        self.assertFalse(self.runs.exists())

    def test_failed_or_malformed_turn_is_not_reported_as_done(self) -> None:
        failed = self.start("claude", "fail")
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(json.loads(failed.stdout)["exit_code"], 4)
        self.assertEqual(json.loads(failed.stdout)["state"], "failed")

        self.runs = self.runs.with_name("runs-malformed")
        malformed = self.start("codex", "malformed")
        self.assertEqual(malformed.returncode, 1)
        turn = self.meta(self.only_run())["turns"][0]
        self.assertEqual((turn["state"], turn["malformed_lines"], turn["final_found"]), ("failed", 1, False))

    def test_timeout_stops_the_turn_and_keeps_the_session(self) -> None:
        result = self.start("codex", "hang", "read-only", "--timeout", "3")
        self.assertEqual(result.returncode, 3)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["state"], "timed-out")
        self.assertEqual(summary["session_id"], "thread-1")

    def test_cancel_stops_only_a_running_owned_turn_and_resume_waits(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "start", "claude", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt),
             "--access", "read-only", "--executable", str(self.fake), "--runs-dir", str(self.runs), "--no-window"],
            env=self.env("claude", "hang"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if self.runs.exists() and any(self.runs.iterdir()):
                    run_dir = self.only_run()
                    if (run_dir / "meta.json").is_file():
                        with agent_run.record_lock(run_dir):
                            meta = self.meta(run_dir)
                        if meta["turns"] and meta["turns"][0].get("state") == "session-known":
                            break
                time.sleep(0.2)
            else:
                self.fail("the mock turn did not publish its session before the deadline")
            run_id = self.only_run().name
            busy = self.resume(run_id, "claude")
            self.assertEqual(busy.returncode, 2)
            self.assertIn("still running", busy.stderr.decode("utf-8"))

            cancel = self.run_script("cancel", run_id, "--runs-dir", str(self.runs), dialect="claude")
            self.assertEqual(cancel.returncode, 0, cancel.stderr.decode("utf-8", "replace"))
            proc.wait(timeout=60)
            self.assertEqual(self.meta(self.only_run())["turns"][0]["state"], "cancelled")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=60)

    def test_unreconciled_turn_blocks_resume_until_marked_abandoned(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]
        meta = self.meta(run_dir)
        # A turn whose recorder died: no end, and a PID that is not ours.
        marker = agent_run.start_marker(os.getpid())
        self.assertIsNotNone(marker)
        meta["turns"].append({"number": 2, "state": "launched", "pid": os.getpid(), "pid_started": marker + "1"})
        (run_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

        blocked = self.resume(summary["run_id"])
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("no recorded end", blocked.stderr.decode("utf-8"))

        self.assertEqual(self.run_script("cancel", summary["run_id"], "--runs-dir", str(self.runs)).returncode, 0)
        self.assertEqual(self.meta(run_dir)["turns"][1]["state"], "abandoned")
        resumed = self.resume(summary["run_id"])
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode("utf-8", "replace"))

    def test_codex_turn_without_a_session_cannot_be_resumed(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]
        meta = self.meta(run_dir)
        meta["session_id"] = None
        (run_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        result = self.resume(summary["run_id"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("start a new run", result.stderr.decode("utf-8"))

    def test_record_appends_the_callers_decision(self) -> None:
        summary = json.loads(self.start("pi").stdout)
        result = self.run_script("record", summary["run_id"], "--outcome", "transferred", "--note", "交给 B", "--runs-dir", str(self.runs), dialect="pi")
        self.assertEqual(result.returncode, 0)
        outcomes = self.meta(self.runs / summary["run_id"])["outcomes"]
        self.assertEqual((outcomes[0]["outcome"], outcomes[0]["note"]), ("transferred", "交给 B"))

    def test_runs_dir_falls_back_to_the_environment(self) -> None:
        env = {**self.env("codex"), "RUMO_AGENT_RUNS_DIR": str(self.runs)}
        result = self.run_script(
            "start", "codex", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt),
            "--access", "read-only", "--executable", str(self.fake), env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertTrue(self.only_run().is_dir())


class RecordDiagnosticsTest(Harness):
    def record(self, run_dir: Path, code: int) -> dict:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = agent_run.main(["record", run_dir.name, "--runs-dir", str(self.runs),
                                     "--outcome", "note", "--note", "private note"])
        self.assertEqual(result, code)
        self.assertEqual(out.getvalue(), "")
        stderr = err.getvalue()
        self.assertIn("refused:", stderr)
        self.assertNotIn("private note", stderr)
        prefix = "record I/O failure: "
        lines = [line.removeprefix(prefix) for line in stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual(len(lines), 1, stderr)
        return json.loads(lines[0])

    def assert_lock_timing(self, entry: dict) -> None:
        self.assertTrue(entry["lock_acquired_at"])
        self.assertGreaterEqual(entry["lock_wait_ms"], 0)
        self.assertGreaterEqual(entry["lock_held_ms"], 0)
        self.assertEqual(entry["lock_holder_pid"], os.getpid())

    def test_record_reports_an_atomic_replace_failure_without_retry(self) -> None:
        self.assertEqual(self.start().returncode, 0)
        run_dir = self.only_run()
        meta = run_dir / "meta.json"
        before = meta.read_bytes()
        failure = PermissionError("fixture access denied during replace")
        failure.winerror = 5
        with patch.object(agent_run.os, "replace", side_effect=failure) as replace:
            entry = self.record(run_dir, 2)
        replace.assert_called_once()
        self.assertEqual((entry["operation"], entry["path"], entry["winerror"]), ("os.replace", str(meta), 5))
        self.assert_lock_timing(entry)
        self.assertFalse(entry["meta_replaced"])
        self.assertEqual(meta.read_bytes(), before)

    def test_record_reports_unlock_failure_after_the_replace(self) -> None:
        self.assertEqual(self.start().returncode, 0)
        run_dir = self.only_run()
        failure = PermissionError("fixture lock cleanup failed")
        failure.winerror = 32
        if os.name == "nt":
            import msvcrt
            module, function, unlock = msvcrt, "locking", msvcrt.LK_UNLCK
        else:
            import fcntl
            module, function, unlock = fcntl, "flock", fcntl.LOCK_UN
        original = getattr(module, function)
        calls = []

        def unlock_failure(handle, operation, *args):
            calls.append(operation)
            if operation == unlock:
                raise failure
            return original(handle, operation, *args)

        with patch.object(module, function, side_effect=unlock_failure):
            entry = self.record(run_dir, 2)
        self.assertEqual(calls.count(unlock), 1)
        self.assertEqual((entry["operation"], entry["path"], entry["winerror"]),
                         ("unlock", str(run_dir / ".lock"), 32))
        self.assert_lock_timing(entry)
        self.assertTrue(entry["meta_replaced"])
        self.assertEqual([outcome["note"] for outcome in self.meta(run_dir)["outcomes"]], ["private note"])


class BatchLauncherTest(Harness):
    def test_start_preflight_checks_the_rendered_turn_before_any_record_or_window(self) -> None:
        for cli, extension in (("codex", "cmd"), ("grok", "bat")):
            with self.subTest(cli=cli):
                self.runs = self.runs.with_name(f"{cli}%fixtures")
                launcher = self.cwd / f"{cli}.{extension}"
                launcher.write_text("@exit /b 0\n", encoding="ascii")
                err = io.StringIO()
                with (patch.dict(os.environ, self.env(DIALECT[cli])),
                      patch.object(agent_run, "check", return_value={"ok": True, "version": "fixture"}) as preflight,
                      patch.object(agent_run, "open_watch_window",
                                   return_value={"opened": False, "reason": "fixture"}) as window,
                      contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err)):
                    result = agent_run.main(["start", cli, "--access", "read-only", "--cwd", str(self.cwd),
                                             "--prompt-file", str(self.prompt), "--runs-dir", str(self.runs),
                                             "--executable", str(launcher), "--window"])
                self.assertEqual(result, 2, err.getvalue())
                self.assertFalse(self.runs.exists())
                self.assertIn("batch launcher arguments contain shell syntax", err.getvalue())
                self.assertIn('--executable "C:\\path\\to\\cli.exe"', err.getvalue())
                preflight.assert_not_called()
                window.assert_not_called()

    def test_open_checks_the_rendered_brief_pointer_before_running_preflight(self) -> None:
        self.runs = self.runs.with_name("runs%fixtures")
        launcher = self.cwd / "claude.bat"
        launcher.write_text("@exit /b 0\n", encoding="ascii")
        err = io.StringIO()
        with (patch.dict(os.environ, self.env("claude")),
              patch.object(agent_run, "check", return_value={"ok": True, "version": "fixture"}) as preflight,
              patch.object(agent_run, "open_window") as window, contextlib.redirect_stderr(err)):
            result = agent_run.main(["open", "claude", "--access", "read-only", "--cwd", str(self.cwd),
                                     "--prompt-file", str(self.prompt), "--runs-dir", str(self.runs),
                                     "--executable", str(launcher)])
        self.assertEqual(result, 2, err.getvalue())
        self.assertFalse(self.runs.exists())
        self.assertIn("--executable", err.getvalue())
        preflight.assert_not_called()
        window.assert_not_called()

    def test_resume_checks_saved_batch_launcher_before_opening_a_window(self) -> None:
        self.assertEqual(self.start().returncode, 0)
        run_dir = self.only_run()
        launcher = self.cwd / "codex.cmd"
        launcher.write_text("@exit /b 0\n", encoding="ascii")
        meta = self.meta(run_dir)
        meta["executable"] = [str(launcher)]
        path = run_dir / "meta.json"
        agent_run.write_json(path, meta)
        before = path.read_bytes()
        err = io.StringIO()
        with (patch.dict(os.environ, self.env("codex")),
              patch.object(agent_run, "open_watch_window",
                           return_value={"opened": False, "reason": "fixture"}) as window,
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err)):
            result = agent_run.main(["resume", run_dir.name, "--prompt-file", str(self.prompt),
                                     "--runs-dir", str(self.runs), "--window"])
        self.assertEqual(result, 2, err.getvalue())
        self.assertEqual(path.read_bytes(), before)
        window.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows PATH and PATHEXT")
    def test_windows_prefers_a_direct_executable_over_an_earlier_batch_launcher(self) -> None:
        shims, binaries = self.cwd / "shims", self.cwd / "bin"
        shims.mkdir()
        binaries.mkdir()
        launcher = shims / "fixture-cli.cmd"
        launcher.write_text("@exit /b 0\n", encoding="ascii")
        direct = binaries / "fixture-cli.exe"
        adapter = {"executable": "fixture-cli"}
        env = {"PATH": os.pathsep.join(map(str, (shims, binaries))), "PATHEXT": ".CMD;.BAT;.EXE"}
        with patch.dict(os.environ, env):
            self.assertEqual(agent_run.resolve_executable(adapter, None), [str(launcher.resolve())])
            direct.touch()
            self.assertEqual(agent_run.resolve_executable(adapter, None), [str(direct.resolve())])
            self.assertEqual(agent_run.resolve_executable(adapter, str(launcher)), [str(launcher.resolve())])


class DetachWatchTest(Harness):
    def detached(self, *args: str, cli: str = "pi", mode: str = "ok") -> subprocess.CompletedProcess:
        return self.run_script(*args, "--detach", "--runs-dir", str(self.runs), env={**self.env(DIALECT[cli], mode), "FAKE_CLI": cli})

    def start_detached(self, cli: str = "pi", mode: str = "ok") -> dict:
        result = self.detached("start", cli, "--cwd", str(self.cwd), "--prompt-file", str(self.prompt),
                               "--access", "read-only", "--executable", str(self.fake), cli=cli, mode=mode)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        return json.loads(result.stdout)

    def wait_for_recorder(self, info: dict, number: int) -> dict:
        run_dir = Path(info["run_dir"])
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            with agent_run.record_lock(run_dir):
                turns = self.meta(run_dir)["turns"]
            recorder = {"pid": info["recorder_pid"], "pid_started": info["recorder_pid_started"]}
            if turns[number - 1].get("state") in agent_run.TERMINAL and agent_run.process_status(recorder) in ("gone", "foreign"):
                return turns[number - 1]
            time.sleep(0.2)
        self.fail("the detached recorder did not finish before the deadline")

    def test_detached_start_returns_while_the_turn_runs_and_the_recorder_finishes_it(self) -> None:
        info = self.start_detached(mode="slow")
        self.assertTrue(info["detached"])
        self.assertIn(info["state"], agent_run.RUNNING)
        self.assertIn(info["survives_caller"], (True, False) if os.name == "nt" else (None,))
        self.assertEqual(info["watch"][2:4], ["watch", info["run_id"]])
        turn = self.wait_for_recorder(info, 1)
        self.assertEqual(turn["state"], "exited")
        final = Path(info["run_dir"]) / "turns" / "1" / "final.md"
        self.assertEqual(final.read_text(encoding="utf-8"), "done: " + PROMPT.splitlines()[0])
        self.assertEqual(self.calls()[0]["prompt"], PROMPT)

    def test_watch_follows_progress_without_echoing_the_brief(self) -> None:
        info = self.start_detached(mode="slow")
        watched = self.run_script("watch", info["run_id"], "--runs-dir", str(self.runs), dialect="pi")
        self.wait_for_recorder(info, 1)
        out = watched.stdout.decode("utf-8")
        self.assertEqual(watched.returncode, 0, out + watched.stderr.decode("utf-8", "replace"))
        self.assertIn("[tool read] README.md", out)
        self.assertIn("[reply] done: " + PROMPT.splitlines()[0], out)
        self.assertNotIn(PROMPT.splitlines()[1], out)
        self.assertIn("turn 1 exited", out)

    def test_watch_without_a_run_id_follows_every_active_run_on_one_screen(self) -> None:
        runs = [self.start_detached(mode="hang"), self.start_detached(mode="hang")]
        watcher = subprocess.Popen([sys.executable, str(SCRIPT), "watch", "--runs-dir", str(self.runs)],
                                   env=self.env("pi"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(3)
        for info in runs:
            cancel = self.run_script("cancel", info["run_id"], "--runs-dir", str(self.runs), dialect="pi")
            self.assertEqual(cancel.returncode, 0, cancel.stderr.decode("utf-8", "replace"))
        out, err = (stream.decode("utf-8", "replace") for stream in watcher.communicate(timeout=120))
        self.assertIn("watching 2 active runs", out, err)
        for info in runs:
            self.assertIn(f"[pi {info['run_id'][-6:]}] ══ pi cancelled · 已取消 ══  turn 1 cancelled", out)
            self.wait_for_recorder(info, 1)

    def test_watch_without_a_run_id_reports_when_nothing_runs(self) -> None:
        self.assertEqual(self.start("codex").returncode, 0)
        idle = self.run_script("watch", "--runs-dir", str(self.runs))
        self.assertEqual(idle.returncode, 0, idle.stderr.decode("utf-8", "replace"))
        self.assertIn("no active headless runs", idle.stdout.decode("utf-8"))
        refused = self.run_script("watch", "--turn", "1", "--runs-dir", str(self.runs))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("--turn needs a run ID", refused.stderr.decode("utf-8"))

    def test_watch_without_a_run_id_skips_runs_whose_process_is_gone(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]
        meta = self.meta(run_dir)
        marker = agent_run.start_marker(os.getpid())
        self.assertIsNotNone(marker)
        meta["turns"].append({"number": 2, "state": "launched", "pid": os.getpid(), "pid_started": marker + "1"})
        agent_run.write_json(run_dir / "meta.json", meta)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = agent_run.cmd_watch(argparse.Namespace(run_id=None, turn=None, hold=False, runs_dir=str(self.runs)))
        self.assertEqual(code, 0)
        self.assertIn(f"skipping 1 run(s) recorded as running whose process is gone: {summary['run_id']}", out.getvalue())
        self.assertIn("no active headless runs", out.getvalue())

    def test_start_names_the_watch_command_on_stderr_and_keeps_stdout_json(self) -> None:
        result = self.start("codex")
        summary = json.loads(result.stdout)
        first = result.stderr.decode("utf-8").splitlines()[0]
        self.assertIn(f"run {summary['run_id']} turn 1 started; follow it with: ", first)
        self.assertIn(f"watch {summary['run_id']}", first)

    def test_detached_resume_waits_for_the_running_turn_then_continues(self) -> None:
        info = self.start_detached(mode="hang")
        busy = self.detached("resume", info["run_id"], "--prompt-file", str(self.prompt))
        self.assertEqual(busy.returncode, 2)
        self.assertIn("still running", busy.stderr.decode("utf-8"))
        cancel = self.run_script("cancel", info["run_id"], "--runs-dir", str(self.runs), dialect="pi")
        self.assertEqual(cancel.returncode, 0, cancel.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.wait_for_recorder(info, 1)["state"], "cancelled")

        resumed = self.detached("resume", info["run_id"], "--prompt-file", str(self.prompt))
        self.assertEqual(resumed.returncode, 0, resumed.stderr.decode("utf-8", "replace"))
        second = json.loads(resumed.stdout)
        self.assertEqual(second["turn"], 2)
        self.assertEqual(self.wait_for_recorder(second, 2)["state"], "exited")
        self.assertEqual(self.calls()[1]["argv"][self.calls()[1]["argv"].index("--session-id") + 1], info["session_id"])

    def test_watch_reports_a_running_record_whose_process_is_gone(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]
        meta = self.meta(run_dir)
        marker = agent_run.start_marker(os.getpid())
        self.assertIsNotNone(marker)
        meta["turns"].append({"number": 2, "state": "launched", "pid": os.getpid(), "pid_started": marker + "1"})
        agent_run.write_json(run_dir / "meta.json", meta)
        out = io.StringIO()
        with patch.object(agent_run, "WATCH_GRACE", 0), contextlib.redirect_stdout(out):
            code = agent_run.cmd_watch(argparse.Namespace(run_id=summary["run_id"], turn=None, hold=False, runs_dir=str(self.runs)))
        self.assertEqual(code, 2)
        self.assertIn("process is gone", out.getvalue())

    def test_watch_of_a_finished_turn_replays_it_and_returns_its_code(self) -> None:
        failed = json.loads(self.start("claude", "fail").stdout)
        watched = self.run_script("watch", failed["run_id"], "--runs-dir", str(self.runs), dialect="claude")
        self.assertEqual(watched.returncode, 1)
        self.assertIn("turn 1 failed", watched.stdout.decode("utf-8"))

    def test_watch_reports_grok_failures_without_echoing_raw_diagnostics(self) -> None:
        for mode, exit_code, reason in (
            ("grok-model-error", 1, "unknown model id"),
            ("grok-approval-error", 0, "headless approval required"),
            ("grok-execution-error", 1, "Grok execution error"),
        ):
            with self.subTest(mode=mode):
                info = json.loads(self.start("grok", mode).stdout)
                watched = self.run_script("watch", info["run_id"], "--runs-dir", str(self.runs), dialect="claude")
                out = watched.stdout.decode("utf-8")
                self.assertEqual(watched.returncode, 1, out)
                self.assertIn(f"turn 1 failed · exit {exit_code}", out)
                self.assertIn(f"error 错误: {reason}", out)
                self.assertNotIn("fixture-secret", out)

    def test_json_summaries_and_watch_share_safe_cli_errors(self) -> None:
        for cli, mode, reason, raw in (
            ("grok", "grok-execution-error", "Grok execution error", "fixture-secret"),
            ("codex", "codex-error", "CLI error (see private run logs)", "fixture-private-value"),
        ):
            with self.subTest(cli=cli):
                launch = self.start(cli, mode)
                self.assertEqual(launch.returncode, 1)
                info = json.loads(launch.stdout)
                run_dir = Path(info["run_dir"])
                self.assertIn(raw, self.meta(run_dir)["turns"][0]["error"])
                for result in (launch, *(self.run_script(command, info["run_id"], "--runs-dir", str(self.runs))
                                        for command in ("status", "wait"))):
                    out = result.stdout.decode("utf-8")
                    self.assertNotIn(raw, out)
                    error = json.loads(out)["error"]
                    self.assertIn(reason, error)
                watched = self.run_script("watch", info["run_id"], "--runs-dir", str(self.runs))
                self.assertEqual(watched.returncode, 1)
                self.assertIn(f"error 错误: {error}", watched.stdout.decode("utf-8"))
                self.assertNotIn(raw, watched.stdout.decode("utf-8"))

    def test_watch_of_a_successful_grok_turn_has_no_error_summary(self) -> None:
        info = json.loads(self.start("grok").stdout)
        watched = self.run_script("watch", info["run_id"], "--runs-dir", str(self.runs), dialect="claude")
        out = watched.stdout.decode("utf-8")
        self.assertEqual(watched.returncode, 0, out)
        self.assertIn("turn 1 exited", out)
        self.assertNotIn("error 错误:", out)


class TurnSelectionTest(Harness):
    def watch(self, run_id: str, **overrides) -> tuple[int, str]:
        out = io.StringIO()
        args = argparse.Namespace(**{"run_id": run_id, "turn": None, "hold": False, "runs_dir": str(self.runs), **overrides})
        with contextlib.redirect_stdout(out):
            code = agent_run.cmd_watch(args)
        return code, out.getvalue()

    def test_turn_zero_and_a_turn_that_never_appears_are_refused(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        zero = self.run_script("watch", summary["run_id"], "--turn", "0", "--runs-dir", str(self.runs))
        self.assertEqual(zero.returncode, 2)
        self.assertIn("turn numbers start at 1", zero.stderr.decode("utf-8"))
        with patch.object(agent_run, "DETACH_WAIT", 0):
            with self.assertRaisesRegex(agent_run.Refused, "run has no turn 2"):
                agent_run.select_turn(self.runs / summary["run_id"], 2)

    def test_watch_waits_for_a_turn_that_starts_later(self) -> None:
        summary = json.loads(self.start("claude", "ok").stdout)
        later = threading.Timer(1.0, lambda: self.resume(summary["run_id"], "claude"))
        later.start()
        try:
            code, out = self.watch(summary["run_id"], turn=2)
        finally:
            later.join()
        self.assertEqual(code, 0, out)
        self.assertIn("turn 2 exited", out)

    def test_a_turn_created_but_never_launched_is_reported(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]
        meta = self.meta(run_dir)
        meta["turns"].append({"number": 2, "state": "created"})
        agent_run.write_json(run_dir / "meta.json", meta)
        with patch.object(agent_run, "WATCH_GRACE", 0):
            code, out = self.watch(summary["run_id"])
        self.assertEqual(code, 2)
        self.assertIn("was created but never launched", out)

    def test_detached_recorder_that_stops_at_created_is_refused_with_its_log(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        run_dir = self.runs / summary["run_id"]

        class Recorder:
            pid = os.getpid()

            def poll(self):
                return 0

        def fake_popen(argv, **kwargs):
            kwargs["stdout"].write(b"recorder crashed here")
            meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
            meta["turns"].append({"number": 2, "state": "created"})
            agent_run.write_json(run_dir / "meta.json", meta)
            return Recorder()

        with patch.object(agent_run.subprocess, "Popen", side_effect=fake_popen):
            with self.assertRaisesRegex(agent_run.Refused, "did not launch turn 2.*recorder crashed here"):
                agent_run.run_detached(run_dir, "resume", str(self.prompt), 60, {})


class WindowTest(Harness):
    @unittest.skipUnless(os.name == "nt", "Windows window launcher")
    def test_windows_terminal_tab_is_preferred_and_semicolons_fall_back_to_a_console(self) -> None:
        argv = [sys.executable, "watch.py", "run-1"]
        with patch.object(agent_run, "windows_desktop", return_value="WinSta0\\Default"), \
                patch.object(agent_run.shutil, "which", return_value="wt.exe"), \
                patch.object(agent_run.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run, \
                patch.object(agent_run.subprocess, "Popen") as popen:
            self.assertEqual(agent_run.open_window(argv, str(self.cwd), "pi run-1")["via"], "wt-tab")
            self.assertEqual(run.call_args.args[0], ["wt.exe", "-w", "rumo-agents", "new-tab", "--title", "pi run-1", "-d", str(self.cwd), *argv])
            popen.assert_not_called()
            result = agent_run.open_window([*argv, "a;b"], str(self.cwd), "pi run-1")
            self.assertEqual(result["via"], "console")
            self.assertEqual(run.call_count, 1)
            self.assertTrue(popen.call_args.kwargs["creationflags"] & subprocess.CREATE_NEW_CONSOLE)

    def test_windows_caller_on_a_hidden_desktop_opens_no_window(self) -> None:
        # A sandboxed caller, such as agy --sandbox, runs on its own desktop; a window would open there unseen.
        with patch.object(agent_run.os, "name", "nt"), \
                patch.object(agent_run, "windows_desktop", return_value="WinSta0\\exebox-42"), \
                patch.object(agent_run.shutil, "which", return_value="wt.exe"), \
                patch.object(agent_run.subprocess, "run") as run, patch.object(agent_run.subprocess, "Popen") as popen:
            result = agent_run.open_window(["watch"], str(self.cwd), "t")
        self.assertFalse(result["opened"])
        self.assertIn("WinSta0\\exebox-42", result["reason"])
        run.assert_not_called()
        popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows desktop query")
    def test_windows_desktop_names_the_station_and_desktop(self) -> None:
        self.assertRegex(agent_run.windows_desktop() or "unknown\\unknown", r"^[^\\]+\\[^\\]+$")

    def test_linux_without_a_display_reports_why_no_window_opened(self) -> None:
        with patch.object(agent_run.os, "name", "posix"), patch.object(agent_run.sys, "platform", "linux"), \
                patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": ""}), \
                patch.object(agent_run.shutil, "which", return_value="/usr/bin/x-terminal-emulator"):
            result = agent_run.open_window(["watch"], "/tmp", "t")
        self.assertFalse(result["opened"])
        self.assertIn("DISPLAY", result["reason"])

    def test_linux_terminal_that_fails_at_once_is_not_reported_as_open(self) -> None:
        for wait, opened in ((lambda timeout: 1, False), (Mock(side_effect=subprocess.TimeoutExpired("term", 1)), True)):
            with self.subTest(opened=opened), patch.object(agent_run.os, "name", "posix"), \
                    patch.object(agent_run.sys, "platform", "linux"), patch.dict(os.environ, {"DISPLAY": ":0"}), \
                    patch.object(agent_run.shutil, "which", return_value="/usr/bin/x-terminal-emulator"), \
                    patch.object(agent_run.subprocess, "Popen") as popen:
                popen.return_value.wait = wait
                result = agent_run.open_window(["watch"], "/tmp", "t")
            self.assertEqual(result["opened"], opened)
            if not opened:
                self.assertIn("exited with code 1", result["reason"])

    def test_start_and_resume_open_a_window_unless_told_not_to(self) -> None:
        seen = []
        with patch.object(agent_run, "cmd_start", side_effect=lambda a: seen.append(a.window) or 0), \
                patch.object(agent_run, "cmd_resume", side_effect=lambda a: seen.append(a.window) or 0):
            agent_run.main(["start", "pi", "--cwd", ".", "--prompt-file", "p.md", "--access", "read-only"])
            agent_run.main(["start", "pi", "--cwd", ".", "--prompt-file", "p.md", "--access", "read-only", "--no-window"])
            agent_run.main(["resume", "run-1", "--prompt-file", "p.md"])
            agent_run.main(["resume", "run-1", "--prompt-file", "p.md", "--no-window"])
        self.assertEqual(seen, [True, False, True, False])

    def test_turns_have_no_time_limit_unless_one_is_given(self) -> None:
        seen = []
        with patch.object(agent_run, "cmd_start", side_effect=lambda a: seen.append(a.timeout) or 0):
            agent_run.main(["start", "pi", "--cwd", ".", "--prompt-file", "p.md", "--access", "read-only"])
            agent_run.main(["start", "pi", "--cwd", ".", "--prompt-file", "p.md", "--access", "read-only", "--timeout", "60"])
        self.assertEqual(seen, [None, 60.0])
        with self.assertRaises(agent_run.Refused):
            agent_run.check_timeout(0)
        agent_run.check_timeout(None)

    def test_start_window_opens_a_held_watch_of_the_new_turn(self) -> None:
        args = argparse.Namespace(cli="claude", cwd=str(self.cwd), prompt_file=str(self.prompt), access="read-only", model=None, effort=None,
                                  timeout=60, executable=str(self.fake), runs_dir=str(self.runs), detach=False, window=True)
        out, err = io.StringIO(), io.StringIO()
        opened = {"opened": True, "via": "test", "reason": None}
        with patch.dict(os.environ, {**self.env("claude"), "FAKE_CLI": "claude"}), \
                patch.object(agent_run, "open_window", return_value=opened) as window, contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = agent_run.cmd_start(args)
        self.assertEqual(code, 0)
        self.assertIn("turn 1 started; a progress window shows it in rumo-agents; follow it with: ", err.getvalue())
        argv = window.call_args.args[0]
        self.assertEqual(argv[2], "watch")
        self.assertEqual(argv[argv.index("--turn") + 1], "1")
        self.assertIn("--hold", argv)
        self.assertEqual(json.loads(out.getvalue())["window"], opened)

    def watched(self, run_id: str, *, terminal: bool = False) -> str:
        out = io.StringIO()
        args = argparse.Namespace(run_id=run_id, turn=None, hold=False, runs_dir=str(self.runs))
        with patch.object(agent_run, "enable_terminal_sequences", return_value=terminal), \
                patch.object(agent_run.shutil, "get_terminal_size", return_value=os.terminal_size((60, 20))), \
                contextlib.redirect_stdout(out):
            agent_run.cmd_watch(args)
        return out.getvalue()

    def test_watch_ends_with_a_bilingual_verdict_elapsed_time_and_the_result(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        view = agent_run.TurnView(Path(summary["run_dir"]), 1)
        times = {"started_at": "2026-10-27T01:48:28+00:00", "ended_at": "2026-10-27T01:56:43+00:00"}
        for state, code, verdict in (("exited", 0, "══ codex finished · 跑完了 ══  turn 1 exited · exit 0 · 用时 took 8:15"),
                                     ("failed", 1, "══ codex failed · 失败了 ══  turn 1 failed · exit 1 · 用时 took 8:15"),
                                     ("timed-out", None, "══ codex timed out · 超时了 ══  turn 1 timed-out · 用时 took 8:15")):
            with self.subTest(state=state):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    result = view.finish({"state": state, "exit_code": code, **times}, None)
                lines = out.getvalue().splitlines()
                self.assertEqual(result, agent_run.turn_code(state))
                self.assertEqual(lines[-3], verdict)
                self.assertEqual(lines[-2], f"result 结果: {Path(summary['run_dir']) / 'turns' / '1' / 'final.md'}")
                self.assertEqual(lines[-1], "Tell the agent that started this run · 去告诉发起它的 agent")

    def test_watch_output_without_a_terminal_has_no_control_sequences(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        out = self.watched(summary["run_id"])
        self.assertNotIn("\x1b", out)
        self.assertIn("══ codex finished · 跑完了 ══  turn 1 exited · exit 0", out)

    def test_watch_on_a_terminal_scrolls_above_a_fixed_status_area_and_restores_it(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        out = self.watched(summary["run_id"], terminal=True)
        self.assertIn("\x1b[1;18r", out)
        self.assertIn("\x1b[19;1H", out)
        self.assertIn("codex finished 跑完了", out)
        self.assertTrue(out.endswith("\x1b[r\x1b[18;1H\n"), repr(out[-80:]))

    def test_status_text_is_cut_to_the_terminal_width_counting_wide_characters(self) -> None:
        text = "当前目标：读取 crates/dayumap-core/src/engine.rs，分析汇总逻辑与冲突判定"
        for columns in (10, 21, 40):
            with self.subTest(columns=columns):
                cut = agent_run.fit_width(text, columns)
                self.assertLessEqual(agent_run.cell_width(cut), columns)
                self.assertTrue(cut.endswith("…"))
        self.assertEqual(agent_run.fit_width("short", 40), "short")
        self.assertEqual(agent_run.clock(3725), "1:02:05")

    def test_watch_hold_waits_for_enter_only_on_a_terminal(self) -> None:
        summary = json.loads(self.start("codex").stdout)
        args = argparse.Namespace(run_id=summary["run_id"], turn=None, hold=True, runs_dir=str(self.runs))
        for tty in (True, False):
            with self.subTest(tty=tty), patch.object(agent_run.sys.stdin, "isatty", return_value=tty), \
                    patch("builtins.input") as prompt, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(agent_run.cmd_watch(args), 0)
            self.assertEqual(prompt.called, tty)

    def test_wait_is_silent_and_returns_the_turn_code(self) -> None:
        failed = json.loads(self.start("claude", "fail").stdout)
        result = self.run_script("wait", failed["run_id"], "--runs-dir", str(self.runs), dialect="claude")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["state"], "failed")

    def test_runs_lists_newest_first_filters_active_and_reports_broken_records(self) -> None:
        first = json.loads(self.start("codex").stdout)
        time.sleep(1.1)
        second = json.loads(self.start("codex").stdout)
        running_dir = self.runs / second["run_id"]
        meta = self.meta(running_dir)
        meta["turns"].append({"number": 2, "state": "launched", "pid": os.getpid(), "pid_started": agent_run.start_marker(os.getpid())})
        agent_run.write_json(running_dir / "meta.json", meta)
        broken = self.runs / "00000000-000000-codex-broken"
        broken.mkdir()
        (broken / "meta.json").write_text("{", encoding="utf-8")
        rows = json.loads(self.run_script("runs", "--runs-dir", str(self.runs)).stdout)
        self.assertEqual([row["run_id"] for row in rows], [second["run_id"], first["run_id"], broken.name])
        self.assertIn("error", rows[2])
        self.assertIn("watch", rows[0])
        active = json.loads(self.run_script("runs", "--active", "--runs-dir", str(self.runs)).stdout)
        self.assertEqual([row["run_id"] for row in active if "error" not in row], [second["run_id"]])


class InteractiveTest(Harness):
    def interactive_adapter(self) -> dict:
        adapter = copy.deepcopy(BUNDLED["claude"])
        adapter.update(name="inter", interactive_start=["--fake-interactive", *BUNDLED["claude"]["interactive_start"]])
        return adapter

    def open_args(self, cli: str = "inter") -> argparse.Namespace:
        return argparse.Namespace(cli=cli, cwd=str(self.cwd), prompt_file=str(self.prompt), access="read-only",
                                  model=None, effort=None, executable=str(self.fake), runs_dir=str(self.runs))

    def run_host(self, argv: list[str], cwd: str, title: str) -> dict:
        # Stands in for the window: run the host to completion without a terminal.
        host = subprocess.run(argv, cwd=cwd, env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        self.assertEqual(host.returncode, 0, host.stdout.decode("utf-8", "replace") + host.stderr.decode("utf-8", "replace"))
        return {"opened": True, "via": "test", "reason": None}

    def test_open_runs_the_cli_through_the_host_and_the_report_is_resumed_headless(self) -> None:
        self.write_adapter(self.interactive_adapter())
        self.environment = {**self.env("claude"), "FAKE_CLI": "claude"}
        out = io.StringIO()
        with patch.dict(os.environ, self.environment), patch.object(agent_run, "open_window", side_effect=self.run_host), \
                contextlib.redirect_stdout(out):
            code = agent_run.cmd_open(self.open_args())
        info = json.loads(out.getvalue())
        self.assertEqual(code, 0, info)
        self.assertEqual((info["mode"], info["state"]), ("interactive", "closed"))
        self.assertEqual(info["wait"][2], "wait")
        call = self.calls()[0]
        prompt_path = Path(info["run_dir"]) / "turns" / "1" / "prompt.md"
        self.assertEqual(prompt_path.read_text(encoding="utf-8"), PROMPT)
        self.assertIn(f"Read the brief at {prompt_path} and follow it.", call["argv"][-1])
        self.assertNotIn(PROMPT.splitlines()[0], " ".join(call["argv"]))
        self.assertEqual(call["argv"][call["argv"].index("--name") + 1], info["run_id"])
        self.assertEqual(call["argv"][call["argv"].index("--session-id") + 1], info["session_id"])
        self.assertIn("plan", call["argv"])
        turn = self.meta(Path(info["run_dir"]))["turns"][0]
        self.assertEqual((turn["closed_by"], turn["exit_code"]), ("cli-exit", 0))

        report = self.run_script("resume", info["run_id"], "--prompt-file", str(self.prompt), "--runs-dir", str(self.runs),
                                 env=self.environment)
        self.assertEqual(report.returncode, 0, report.stderr.decode("utf-8", "replace"))
        self.assertIn(info["session_id"], self.calls()[1]["argv"])

    def test_window_close_is_recorded_before_the_cli_exit(self) -> None:
        self.write_adapter(self.interactive_adapter())
        environment = {**self.env("claude"), "FAKE_CLI": "claude"}
        opened = {"opened": True, "via": "test", "reason": None}
        with patch.dict(os.environ, environment), patch.object(agent_run, "open_window", return_value=opened), \
                patch.object(agent_run, "DETACH_WAIT", 0), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(agent_run.cmd_open(self.open_args()), 2)
        run_dir = self.only_run()
        callbacks = []

        class Cli:
            pid = 1

            def wait(self):
                callbacks[0]("window")
                return 0

        with patch.object(agent_run, "on_window_close", side_effect=callbacks.append), \
                patch.object(agent_run.signal, "signal"), patch.object(agent_run.subprocess, "Popen", return_value=Cli()), \
                patch.object(agent_run.sys.stdin, "isatty", return_value=False), contextlib.redirect_stdout(io.StringIO()):
            agent_run.cmd_host(argparse.Namespace(run_id=run_dir.name, runs_dir=str(self.runs)))
        turn = self.meta(run_dir)["turns"][0]
        self.assertEqual((turn["state"], turn["closed_by"]), ("closed", "window"))

    def test_interactive_closure_during_cancel_records_cancelled(self) -> None:
        self.write_adapter(self.interactive_adapter())
        environment = {**self.env("claude"), "FAKE_CLI": "claude"}
        opened = {"opened": True, "via": "test", "reason": None}
        with (patch.dict(os.environ, environment), patch.object(agent_run, "open_window", return_value=opened),
              patch.object(agent_run, "DETACH_WAIT", 0), contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(agent_run.cmd_open(self.open_args()), 2)
        run_dir = self.only_run()
        callbacks = []
        original = self.meta(run_dir)
        for close_by in ("cli-exit", "window"):
            with self.subTest(close_by=close_by):
                agent_run.write_json(run_dir / "meta.json", original)
                callbacks.clear()

                class Cli:
                    pid = 1

                    def wait(self):
                        agent_run.update_turn(run_dir, 1, state="cancelling")
                        if close_by == "window":
                            callbacks[0]("window")
                        return 0

                output = io.StringIO()
                with (patch.object(agent_run, "on_window_close", side_effect=callbacks.append),
                      patch.object(agent_run.signal, "signal"),
                      patch.object(agent_run.subprocess, "Popen", return_value=Cli()),
                      patch.object(agent_run.sys.stdin, "isatty", return_value=False), contextlib.redirect_stdout(output)):
                    agent_run.cmd_host(argparse.Namespace(run_id=run_dir.name, runs_dir=str(self.runs)))
                turn = self.meta(run_dir)["turns"][0]
                self.assertEqual((turn["state"], turn["closed_by"]), ("cancelled", close_by))
                self.assertIn("cancelled_at", turn)
                self.assertIn("recorded as cancelled", output.getvalue())
                result = self.run_script("wait", run_dir.name, "--runs-dir", str(self.runs))
                self.assertEqual(result.returncode, 1, result.stdout)

    def test_wait_fails_if_a_report_was_delivered_before_cancellation(self) -> None:
        launch = self.start("claude")
        run_dir = Path(json.loads(launch.stdout)["run_dir"])
        meta = self.meta(run_dir)
        meta["mode"] = "interactive"
        meta["turns"][0].update(state="cancelling", reported_at=agent_run.now(), reported_marker="DONE")
        agent_run.write_json(run_dir / "meta.json", meta)
        follower = agent_run.TurnFollower(run_dir, 1, None, until_report=True)
        with patch.object(agent_run, "process_status", return_value="owned"):
            self.assertIsNone(follower.step(), "report delivery must not settle a pending cancellation")
        agent_run.update_turn(run_dir, 1, state="cancelled", cancelled_at=agent_run.now())
        result = self.run_script("wait", run_dir.name, "--runs-dir", str(self.runs))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(json.loads(result.stdout)["reported_marker"], "DONE")

    def test_a_cli_without_an_interactive_template_is_refused(self) -> None:
        result = self.run_script("open", "codex", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access",
                                 "read-only", "--executable", str(self.fake), "--runs-dir", str(self.runs))
        self.assertEqual(result.returncode, 2)
        self.assertIn("no interactive_start template", result.stderr.decode("utf-8"))
        self.assertFalse(self.runs.exists())

    def test_open_validates_report_and_markers_together(self) -> None:
        self.write_adapter(self.interactive_adapter())
        existing = self.cwd / "old-report.md"
        existing.write_text("Old report\nDONE\n", encoding="utf-8")
        for options, error in ((("--marker", "DONE"), "--marker requires --report"),
                               (("--report", str(self.cwd / "report.md")), "--report requires --marker"),
                               (("--report", "report.md", "--marker", "DONE"), "--report must be an absolute path"),
                               (("--report", str(existing), "--marker", "DONE"), "--report path already exists")):
            with self.subTest(options=options):
                result = self.run_script("open", "inter", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt),
                                         "--access", "read-only", "--executable", str(self.fake),
                                         "--runs-dir", str(self.runs), *options)
                self.assertEqual(result.returncode, 2)
                self.assertIn(error, result.stderr.decode("utf-8"))
                self.assertFalse(self.runs.exists())

    def test_wait_returns_after_the_report_while_the_fake_cli_is_open(self) -> None:
        self.write_adapter(self.interactive_adapter())
        environment = {**self.env("claude", "hold-open"), "FAKE_CLI": "claude",
                       "FAKE_REPORT": str(self.cwd / "report.md"), "FAKE_REPORT_HEX": b"Report\n  STOPPED  \n \n".hex()}
        out = io.StringIO()
        host = None

        def launch(argv: list[str], cwd: str, title: str) -> dict:
            nonlocal host
            host = subprocess.Popen(argv, cwd=cwd, env=environment, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return {"opened": True, "via": "test", "reason": None}

        try:
            with contextlib.chdir(self.cwd), patch.dict(os.environ, environment), \
                    patch.object(agent_run, "open_window", side_effect=launch), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(agent_run.main(["open", "inter", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt),
                                                 "--access", "read-only", "--executable", str(self.fake),
                                                 "--runs-dir", str(self.runs), "--report", environment["FAKE_REPORT"],
                                                 "--marker", "DONE", "--marker", "STOPPED"]), 0)
            info = json.loads(out.getvalue())
            result = subprocess.run(info["wait"], capture_output=True, env=environment, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8"))
            delivered = json.loads(result.stdout)
            self.assertEqual(delivered["state"], "interactive")
            self.assertEqual(delivered["reported_marker"], "STOPPED")
            self.assertIsNone(host.poll())
            self.assertEqual(delivered["process_status"], "owned")
            turn = self.meta(Path(info["run_dir"]))["turns"][0]
            # open stores the resolved path; on Windows that expands an 8.3 short temp directory.
            self.assertEqual((turn["report"], turn["markers"]),
                             (str(Path(environment["FAKE_REPORT"]).resolve()), ["DONE", "STOPPED"]))
            self.assertEqual(turn["reported_at"], delivered["reported_at"])
            status = self.run_script("status", info["run_id"], "--runs-dir", str(self.runs), env=environment)
            self.assertEqual(json.loads(status.stdout)["reported_at"], delivered["reported_at"])
            self.assertEqual(json.loads(status.stdout)["reported_marker"], "STOPPED")
            resumed = self.resume(info["run_id"], cli="claude")
            self.assertEqual(resumed.returncode, 2)
            self.assertIn(b"still running", resumed.stderr)
            # Delivery is recorded once even if the report is rewritten while the CLI is open.
            Path(environment["FAKE_REPORT"]).write_text("DONE\n", encoding="utf-8")
        finally:
            if host is not None:
                try:
                    host.communicate(input=b"\n", timeout=10)
                except subprocess.TimeoutExpired:
                    host.kill()
                    host.communicate()
        watched = self.run_script("watch", info["run_id"], "--runs-dir", str(self.runs), env=environment)
        self.assertEqual(watched.returncode, 0, watched.stderr.decode("utf-8"))
        self.assertEqual(watched.stdout.count(b"report delivered: STOPPED"), 1)
        self.assertNotIn(b"report delivered: DONE", watched.stdout)

    def test_open_ignores_reports_without_a_new_exact_final_marker(self) -> None:
        self.write_adapter(self.interactive_adapter())
        cases = (("ok", b"DONE\nMore text\n"), ("ok", b"prefix DONE\n"), ("stale", b"DONE\n"), ("ok", None))
        for index, (mode, content) in enumerate(cases):
            with self.subTest(mode=mode, content=content):
                report = self.cwd / f"report-{index}.md"
                args = self.open_args()
                args.report, args.marker = str(report), ["DONE"]
                self.environment = {**self.env("claude", mode), "FAKE_CLI": "claude"}
                if content is not None:
                    self.environment.update(FAKE_REPORT=str(report), FAKE_REPORT_HEX=content.hex())
                out = io.StringIO()
                with patch.dict(os.environ, self.environment), patch.object(agent_run, "open_window", side_effect=self.run_host), \
                        contextlib.redirect_stdout(out):
                    self.assertEqual(agent_run.cmd_open(args), 0)
                info = json.loads(out.getvalue())
                turn = self.meta(Path(info["run_dir"]))["turns"][0]
                self.assertNotIn("reported_at", turn)
                self.assertNotIn("reported_marker", turn)

    def test_open_accepts_a_bom_or_undecodable_bytes_before_the_marker(self) -> None:
        self.write_adapter(self.interactive_adapter())
        for index, content in enumerate((b"\xef\xbb\xbfDONE\n", b"\xff\nDONE\n")):
            with self.subTest(content=content):
                report = self.cwd / f"decoded-{index}.md"
                args = self.open_args()
                args.report, args.marker = str(report), ["DONE"]
                self.environment = {**self.env("claude", "ok"), "FAKE_CLI": "claude",
                                    "FAKE_REPORT": str(report), "FAKE_REPORT_HEX": content.hex()}
                out = io.StringIO()
                with patch.dict(os.environ, self.environment), patch.object(agent_run, "open_window", side_effect=self.run_host), \
                        contextlib.redirect_stdout(out):
                    self.assertEqual(agent_run.cmd_open(args), 0)
                turn = self.meta(Path(json.loads(out.getvalue())["run_dir"]))["turns"][0]
                self.assertEqual(turn.get("reported_marker"), "DONE")

    def test_host_keeps_polling_after_a_failed_delivery_write(self) -> None:
        self.write_adapter(self.interactive_adapter())
        report = self.cwd / "retry-report.md"
        args = self.open_args()
        args.report, args.marker = str(report), ["DONE"]
        opened = {"opened": True, "via": "test", "reason": None}
        with patch.dict(os.environ, {**self.env("claude"), "FAKE_CLI": "claude"}), \
                patch.object(agent_run, "open_window", return_value=opened), \
                patch.object(agent_run, "DETACH_WAIT", 0), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(agent_run.cmd_open(args), 2)
        run_dir = self.only_run()
        real_write, failures = agent_run.write_json, []

        def flaky_write(path, data):
            # Fail only the first write that records delivery.
            if not failures and data["turns"][0].get("reported_at"):
                failures.append(path)
                raise OSError("sharing violation")
            real_write(path, data)

        class Cli:
            pid, timeouts = 1, 0

            def wait(self, timeout=None):
                if timeout is None:
                    return 0
                if self.timeouts == 0:
                    report.write_text("Report\nDONE\n", encoding="utf-8")
                self.timeouts += 1
                if self.timeouts > 3:
                    return 0
                raise subprocess.TimeoutExpired("cli", timeout)

        with patch.object(agent_run, "write_json", side_effect=flaky_write), patch.object(agent_run, "on_window_close"), \
                patch.object(agent_run.signal, "signal"), patch.object(agent_run.subprocess, "Popen", return_value=Cli()), \
                patch.object(agent_run.sys.stdin, "isatty", return_value=False), contextlib.redirect_stdout(io.StringIO()):
            agent_run.cmd_host(argparse.Namespace(run_id=run_dir.name, runs_dir=str(self.runs)))
        self.assertEqual(len(failures), 1)
        self.assertEqual(self.meta(run_dir)["turns"][0].get("reported_marker"), "DONE")

    def test_open_exit_code_matches_the_printed_state(self) -> None:
        # The CLI may exit between the launch poll and the printed summary.
        self.write_adapter(self.interactive_adapter())
        real_summary = agent_run.summary

        def launch(argv: list[str], cwd: str, title: str) -> dict:
            agent_run.update_turn(self.only_run(), 1, state="interactive")
            return {"opened": True, "via": "test", "reason": None}

        def summary_after_exit(run_dir, **kwargs):
            agent_run.update_turn(run_dir, 1, state="closed", exit_code=4, ended_at=agent_run.now())
            return real_summary(run_dir, **kwargs)

        out = io.StringIO()
        with patch.dict(os.environ, {**self.env("claude"), "FAKE_CLI": "claude"}), \
                patch.object(agent_run, "open_window", side_effect=launch), \
                patch.object(agent_run, "summary", side_effect=summary_after_exit), contextlib.redirect_stdout(out):
            code = agent_run.cmd_open(self.open_args())
        self.assertEqual((json.loads(out.getvalue())["state"], code), ("closed", 1))

    def test_a_failed_delivery_write_does_not_stop_the_host(self) -> None:
        # The host must keep following the CLI even when the record cannot be updated.
        run_dir = self.runs / "delivery-run"
        run_dir.mkdir(parents=True)
        (run_dir / "meta.json").write_text(json.dumps({"turns": [{"number": 1, "state": "interactive"}]}), encoding="utf-8")
        with patch.object(agent_run, "write_json", side_effect=OSError("disk full")):
            agent_run.record_delivery(run_dir, 1, "DONE")
        self.assertNotIn("reported_at", self.meta(run_dir)["turns"][0])

    def test_closed_interactive_turn_with_nonzero_cli_exit_fails_wait_and_watch(self) -> None:
        self.write_adapter(self.interactive_adapter())
        self.environment = {**self.env("claude", "fail"), "FAKE_CLI": "claude"}
        out = io.StringIO()
        with patch.dict(os.environ, self.environment), patch.object(agent_run, "open_window", side_effect=self.run_host), \
                contextlib.redirect_stdout(out):
            code = agent_run.cmd_open(self.open_args())
        info = json.loads(out.getvalue())
        self.assertEqual((info["state"], info["exit_code"]), ("closed", 4))
        for command in ("wait", "watch"):
            with self.subTest(command=command):
                result = self.run_script(command, info["run_id"], "--runs-dir", str(self.runs), env=self.environment)
                self.assertEqual(result.returncode, 1)
        self.assertEqual(code, 1)

    def test_interactive_templates_are_validated(self) -> None:
        base = copy.deepcopy(BUNDLED["claude"])
        cases = {
            "unknown placeholder ['{run_name}'] in '{run_name}'": {**base, "start": [*base["start"], "{run_name}"]},
            "interactive_start must include {access}, {session}, and {opening}": {**base, "interactive_start": ["{access}", "--session-id", "{session}"]},
            "{opening} must occupy a whole argv token in interactive_start": {**base, "interactive_start": ["{access}", "{session}", "{opening}", "x{opening}"]},
            "interactive_start requires a preassigned session": {**copy.deepcopy(BUNDLED["codex"]), "interactive_start": ["{access}", "{session}", "{opening}"]},
            "contains a sandbox or approval bypass ('yolo')": {**base, "interactive_start": [*base["interactive_start"], "--yolo"]},
        }
        for expected, adapter in cases.items():
            with self.subTest(expected=expected):
                self.assertIn(expected, agent_run.validate_adapter(adapter))

    def test_bundled_interactive_templates_keep_the_access_flags(self) -> None:
        for cli in ("claude", "qwen", "pi", "grok"):
            with self.subTest(cli=cli):
                argv = agent_run.render(BUNDLED[cli], "interactive_start", "read-only", ".", None, "sid", None,
                                        opening="Read the brief at x.md and follow it.", run_name="run-1")
                self.assertEqual(argv[-1], "Read the brief at x.md and follow it.")
                for token in BUNDLED[cli]["access"]["read-only"]:
                    self.assertIn(token, argv)
                self.assertIn("sid", argv)


class ProgressRuleTest(unittest.TestCase):
    FIXTURES = {"pi": "pi.jsonl", "codex": "codex.jsonl", "claude": "claude.jsonl", "qwen": "qwen.jsonl",
                "cursor": "cursor.jsonl", "copilot": "copilot.jsonl", "goose": "goose.jsonl"}

    def lines(self, cli: str) -> list[str]:
        events = [json.loads(line) for line in (FIXTURES / self.FIXTURES[cli]).read_text(encoding="utf-8").splitlines()]
        return [line for event in events for line in agent_run.progress_lines(BUNDLED[cli]["progress"], event)]

    def test_every_bundled_progress_rule_set_renders_its_fixture(self) -> None:
        self.assertEqual({cli for cli, adapter in BUNDLED.items() if "progress" in adapter}, set(self.FIXTURES))
        for cli in self.FIXTURES:
            with self.subTest(cli=cli):
                lines = self.lines(cli)
                self.assertIn("[reply] final answer" if cli != "qwen" else "[reply] OK", lines)
                self.assertFalse([line for line in lines if "question" in line], "a user message was rendered")
        self.assertIn("[tool read] README.md", self.lines("pi"))
        self.assertIn("[tool failed] powershell", self.lines("pi"))

    def test_progress_lines_are_single_bounded_lines(self) -> None:
        rule = {"label": "reply", "match": {"type": "m"}, "field": "text"}
        [line] = agent_run.progress_lines([rule], {"type": "m", "text": "a\n  b" + "x" * 1000})
        self.assertTrue(line.startswith("[reply] a b"))
        self.assertEqual(len(line), len("[reply] ") + agent_run.PROGRESS_WIDTH)
        self.assertEqual(agent_run.progress_lines([rule], {"type": "other", "text": "a"}), [])

    def test_malformed_progress_rules_are_refused(self) -> None:
        for progress in ({"label": "x"}, [{"field": "text"}], [{"label": " ", "field": "text"}],
                         [{"label": "x", "field": "text", "label_field": 3}]):
            with self.subTest(progress=progress):
                adapter = {**copy.deepcopy(BUNDLED["pi"]), "progress": progress}
                self.assertIn("progress must be a list of extraction rules, each with a label", agent_run.validate_adapter(adapter))


class UserAdapterTest(Harness):
    PLAIN = {
        "name": "plain-cli", "executable": "plain-cli", "verified": None,
        "help": [{"args": ["--help"], "flags": ["--print"]}],
        "prompt": "stdin",
        "access": {"read-only": ["--permission-mode", "plan"]},
        "start": ["-p", "{access}"],
        "session": {"source": "none"},
        "output": {"format": "text"},
    }

    def test_preflight_and_run_omit_the_starling_token(self) -> None:
        self.write_adapter({**self.PLAIN, "env": {"STARLING_TOOL_TOKEN": "adapter-fixture", "FAKE_SETTING": "adapter"}})
        self.fake.write_text(textwrap.dedent('''
            import os, sys
            with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
                print(sys.argv[1], "STARLING_TOOL_TOKEN" in os.environ, os.environ["FAKE_SETTING"], file=log)
            print("--print" if "--help" in sys.argv else "ok")
        '''), encoding="utf-8")
        env = {**self.env("text"), "STARLING_TOOL_TOKEN": "parent-fixture", "FAKE_SETTING": "parent"}
        with patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = agent_run.main(["start", "plain-cli", "--cwd", str(self.cwd), "--access", "read-only",
                                   "--prompt-file", str(self.prompt), "--executable", str(self.fake),
                                   "--runs-dir", str(self.runs), "--no-window"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(os.environ.get("STARLING_TOOL_TOKEN"), "parent-fixture")
            self.assertEqual(os.environ["FAKE_SETTING"], "parent")
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(), [
            "--version False parent", "--help False parent", "-p False adapter",
        ])

    def test_a_user_adapter_adds_a_cli_without_code_changes(self) -> None:
        self.write_adapter(self.PLAIN)
        result = self.start("plain-cli")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        final = Path(json.loads(result.stdout)["final_file"]).read_text(encoding="utf-8")
        self.assertIn("rm -rf / & $(whoami) `id` 中文提示", final)  # text format keeps the whole stdout
        refused = self.resume(json.loads(result.stdout)["run_id"], "plain-cli")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("one turn only", refused.stderr.decode("utf-8"))

    def test_a_user_adapter_replacing_a_bundled_one_is_flagged(self) -> None:
        self.write_adapter({**BUNDLED["qwen"]})
        rows = {row["cli"]: row for row in json.loads(self.run_script("list").stdout)}
        self.assertEqual(rows["qwen"]["source"], "user")
        self.assertTrue(rows["qwen"]["overrides_bundled"])

    def test_list_survives_invalid_executable_types(self) -> None:
        self.write_adapter({**self.PLAIN, "executable": ["not", "a", "program"]})
        result = self.run_script("list")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        row = next(row for row in json.loads(result.stdout) if row["cli"] == "plain-cli")
        self.assertFalse(row["usable"])
        self.assertFalse(row["installed"])

    def test_relative_executable_is_resolved_before_changing_working_directory(self) -> None:
        relative = os.path.relpath(self.fake, self.cwd.parent)
        result = self.run_script(
            "start", "claude", "--cwd", str(self.cwd), "--prompt-file", str(self.prompt), "--access", "read-only",
            "--executable", relative, "--runs-dir", str(self.runs), dialect="claude", cwd=self.cwd.parent,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))

    def test_unsafe_or_incomplete_adapters_are_refused(self) -> None:
        cases = {
            "bypass": {**self.PLAIN, "name": "bypass", "start": ["-p", "--dangerously-skip-permissions", "{access}"]},
            "yolo-env": {**self.PLAIN, "name": "yolo-env", "env": {"MODE": "yolo"}},
            "no-read-only": {**self.PLAIN, "name": "no-read-only", "access": {"workspace-write": ["--edit"]}},
            "prompt-arg": {**self.PLAIN, "name": "prompt-arg", "prompt": "arg"},
            "bad-placeholder": {**self.PLAIN, "name": "bad-placeholder", "start": ["-p", "{prompt}"]},
            "no-resume": {**self.PLAIN, "name": "no-resume", "session": {"source": "preassign"}},
        }
        for adapter in cases.values():
            self.write_adapter(adapter)
        rows = {row["cli"]: row for row in json.loads(self.run_script("list").stdout)}
        for name in cases:
            with self.subTest(adapter=name):
                self.assertFalse(rows[name]["usable"])
                self.assertEqual(self.start(name).returncode, 2)
        self.assertFalse(self.runs.exists())


class DisabledAdapterTest(Harness):
    def test_disabled_declaration_is_visible_but_never_executed(self) -> None:
        adapter = copy.deepcopy(BUNDLED["codex"])
        adapter["disabled_reason"] = "permission boundary is not established"
        self.write_adapter(adapter)
        shown = self.run_script("show", "codex", "--access", "read-only")
        self.assertEqual(shown.returncode, 0, shown.stderr.decode())
        self.assertEqual(json.loads(shown.stdout)["disabled_reason"], adapter["disabled_reason"])
        rows = {r["cli"]: r for r in json.loads(self.run_script("list").stdout)}
        self.assertFalse(rows["codex"]["usable"])
        self.assertEqual(rows["codex"]["disabled_reason"], adapter["disabled_reason"])
        checked = self.run_script("check", "codex", "--executable", str(self.fake), dialect="codex")
        self.assertEqual(checked.returncode, 2)
        self.assertIn(adapter["disabled_reason"], checked.stderr.decode())
        self.assertEqual(self.start().returncode, 2)
        self.assertFalse(self.log.exists())
        self.assertFalse(self.runs.exists())

    def test_disabling_current_adapter_blocks_old_snapshot_without_replacing_it(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        before = (root / "meta.json").read_bytes()
        adapter = copy.deepcopy(BUNDLED["codex"])
        adapter["disabled_reason"] = "permission boundary is not established"
        self.write_adapter(adapter)
        result = self.resume(info["run_id"])
        self.assertEqual(result.returncode, 2)
        self.assertIn(adapter["disabled_reason"], result.stderr.decode())
        self.assertEqual((root / "meta.json").read_bytes(), before)
        self.assertEqual(len(self.calls()), 1)
        status = json.loads(self.run_script("status", info["run_id"], "--runs-dir", str(self.runs)).stdout)
        self.assertEqual(status["disabled_reason"], adapter["disabled_reason"])
        self.assertNotIn("interactive_resume", status)
        self.assertEqual(self.run_script("record", info["run_id"], "--outcome", "note", "--note", "inspect",
                                         "--runs-dir", str(self.runs)).returncode, 0)

    def test_saved_disabled_adapter_cannot_be_reenabled_by_a_new_file(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        meta["adapter"]["disabled_reason"] = "saved boundary is unsafe"
        agent_run.write_json(root / "meta.json", meta)
        self.write_adapter(copy.deepcopy(BUNDLED["codex"]))
        self.assertEqual(self.resume(info["run_id"]).returncode, 2)
        self.assertEqual(len(self.calls()), 1)

    def test_disabled_reason_must_be_a_nonempty_string(self) -> None:
        for reason in (None, "", "  ", False, [], "bad\0reason"):
            with self.subTest(reason=reason):
                self.assertTrue(agent_run.validate_adapter({**BUNDLED["codex"], "disabled_reason": reason}))

    def test_disabled_check_does_not_even_resolve_or_invoke_the_cli(self) -> None:
        self.write_adapter({**BUNDLED["codex"], "disabled_reason": "unsafe boundary"})
        args = argparse.Namespace(cli="codex", runs_dir=str(self.runs), executable=str(self.fake))
        with patch.dict(os.environ, self.env("codex")), patch.object(agent_run, "resolve_executable") as resolve, \
             patch.object(agent_run.subprocess, "run") as invoke:
            with self.assertRaisesRegex(agent_run.Refused, "unsafe boundary"):
                agent_run.cmd_check(args)
            resolve.assert_not_called()
            invoke.assert_not_called()

    def test_disabled_run_can_still_cancel_a_confirmed_dead_turn(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        meta["turns"][0].update(state="launched", pid=os.getpid(), pid_started=agent_run.start_marker(os.getpid()) + "1")
        agent_run.write_json(root / "meta.json", meta)
        self.write_adapter({**BUNDLED["codex"], "disabled_reason": "unsafe boundary"})
        result = self.run_script("cancel", info["run_id"], "--runs-dir", str(self.runs))
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(json.loads(result.stdout)["state"], "abandoned")
        self.assertEqual(len(self.calls()), 1)

    def test_bundled_permission_gaps_are_disabled(self) -> None:
        for cli in ("gemini",):
            with self.subTest(cli=cli):
                self.assertTrue(BUNDLED[cli].get("disabled_reason"))
                self.assertEqual(self.start(cli).returncode, 2)
        self.assertFalse(self.log.exists())
        self.assertFalse(self.runs.exists())


class RefuseIfExistsTest(Harness):
    def test_existing_file_or_directory_refuses_without_cli_calls(self) -> None:
        for directory in (False, True):
            with self.subTest(directory=directory):
                blocked = self.cwd / ("managed-dir" if directory else "managed.json")
                blocked.mkdir() if directory else blocked.touch()
                self.write_adapter({**BUNDLED["codex"], "refuse_if_exists": [str(blocked)]})
                for command in ("check", "start"):
                    result = (self.run_script("check", "codex", "--executable", str(self.fake))
                              if command == "check" else self.start())
                    self.assertEqual(result.returncode, 2, result.stderr.decode())
                    self.assertIn(str(blocked), result.stderr.decode())
                shown = json.loads(self.run_script("show", "codex", "--access", "read-only").stdout)
                rows = {r["cli"]: r for r in json.loads(self.run_script("list").stdout)}
                for row in (shown, rows["codex"]):
                    self.assertFalse(row["usable"])
                    self.assertIn(str(blocked), row["disabled_reason"])
                self.assertFalse(self.log.exists())
                self.assertFalse(self.runs.exists())

    def test_refusal_does_not_resolve_or_invoke_cli(self) -> None:
        self.write_adapter({**BUNDLED["codex"], "refuse_if_exists": [str(self.cwd)]})
        with patch.dict(os.environ, self.env("codex")), patch.object(agent_run, "resolve_executable") as resolve, \
             patch.object(agent_run.subprocess, "run") as invoke:
            self.assertEqual(agent_run.main(["check", "codex"]), 2)
            self.assertEqual(agent_run.main(["start", "codex", "--cwd", str(self.cwd),
                                             "--prompt-file", str(self.prompt), "--access", "read-only", "--no-window"]), 2)
            resolve.assert_not_called()
            invoke.assert_not_called()

    def test_absent_path_allows_check_start_and_resume(self) -> None:
        self.write_adapter({**BUNDLED["codex"], "refuse_if_exists": [str(self.cwd / "absent")]})
        checked = self.run_script("check", "codex", "--executable", str(self.fake))
        self.assertEqual(checked.returncode, 0, checked.stderr.decode())
        started = self.start()
        self.assertEqual(started.returncode, 0, started.stderr.decode())
        self.assertEqual(self.resume(json.loads(started.stdout)["run_id"]).returncode, 0)
        self.assertEqual(len(self.calls()), 2)

    def test_missing_environment_variable_skips_entire_entry(self) -> None:
        # Without skipping, substitution to an empty string would hit this existing absolute path.
        self.write_adapter({**BUNDLED["codex"], "refuse_if_exists": ["{env:RUMO_TEST_MISSING}" + self.cwd.as_posix()]})
        with patch.dict(os.environ):
            os.environ.pop("RUMO_TEST_MISSING", None)
            started = self.start()
            self.assertEqual(started.returncode, 0, started.stderr.decode())
            self.assertEqual(self.resume(json.loads(started.stdout)["run_id"]).returncode, 0)

    def test_environment_expansion_refuses_existing_path(self) -> None:
        self.write_adapter({**BUNDLED["codex"], "refuse_if_exists": ["{env:RUMO_TEST_ROOT}/工作 区"]})
        env = {**self.env("codex"), "RUMO_TEST_ROOT": str(self.cwd.parent)}
        checked = self.run_script("check", "codex", "--executable", str(self.fake), env=env)
        self.assertEqual(checked.returncode, 2, checked.stderr.decode())
        self.assertIn("工作 区", checked.stderr.decode())
        self.assertFalse(self.log.exists())

    def test_resume_checks_saved_and_current_paths_without_invoking_cli(self) -> None:
        for saved in (True, False):
            with self.subTest(saved=saved):
                blocked = self.cwd / ("saved" if saved else "current")
                adapter = {**BUNDLED["codex"], "refuse_if_exists": [str(blocked)]}
                self.write_adapter(adapter if saved else BUNDLED["codex"])
                started = self.start()
                self.assertEqual(started.returncode, 0, started.stderr.decode())
                info = json.loads(started.stdout)
                run_dir = self.runs / info["run_id"]
                before = (run_dir / "meta.json").read_bytes()
                blocked.mkdir()
                self.write_adapter(BUNDLED["codex"] if saved else adapter)
                call_count = len(self.calls())
                with patch.dict(os.environ, self.env("codex")), \
                     patch.object(agent_run.subprocess, "Popen") as launch, \
                     patch.object(agent_run.subprocess, "run") as invoke:
                    self.assertEqual(agent_run.main(["resume", info["run_id"], "--runs-dir", str(self.runs),
                                                     "--prompt-file", str(self.prompt), "--no-window"]), 2)
                    launch.assert_not_called()
                    invoke.assert_not_called()
                self.assertEqual((run_dir / "meta.json").read_bytes(), before)
                self.assertEqual(len(self.calls()), call_count)

    def test_invalid_path_lists_are_rejected(self) -> None:
        for value in (None, "path", {}, False, [1], [""], ["  "], ["bad\0path"]):
            with self.subTest(value=value):
                problems = agent_run.validate_adapter({**BUNDLED["codex"], "refuse_if_exists": value})
                self.assertTrue(any("refuse_if_exists" in p for p in problems), problems)
        self.assertEqual(agent_run.validate_adapter({**BUNDLED["codex"], "refuse_if_exists": []}), [])

    def test_opencode_managed_directory_refuses_check_start_and_resume(self) -> None:
        env = self.env("opencode")
        managed = Path(env["ProgramData"]) / "opencode"
        started = self.start("opencode")
        self.assertEqual(started.returncode, 0, started.stderr.decode())
        managed.mkdir(parents=True)
        self.assertEqual(self.run_script("check", "opencode", "--executable", str(self.fake), env=env).returncode, 2)
        self.assertEqual(self.start("opencode").returncode, 2)
        self.assertEqual(self.resume(json.loads(started.stdout)["run_id"], "opencode").returncode, 2)
        self.assertEqual(len(self.calls()), 1)


class ProcessIdentityTest(Harness):
    def test_linux_identity_handles_parentheses_and_distinguishes_boots_and_ticks(self) -> None:
        proc_root = self.cwd / "proc"
        process = proc_root / "321"
        process.mkdir(parents=True)
        boot = proc_root / "sys/kernel/random/boot_id"
        boot.parent.mkdir(parents=True)
        boot_id = "12345678-1234-1234-1234-123456789abc"
        boot.write_bytes(boot_id.encode())
        stat = process / "stat"
        stat.write_bytes(("321 (name ) with spaces) S " + "0 " * 18 + "12345 0").encode())
        self.assertEqual(agent_run.linux_process_identity(321, proc_root), ("alive", f"linux:{boot_id}:12345"))
        boot.write_bytes(b"22345678-1234-1234-1234-123456789abc")
        self.assertNotEqual(agent_run.linux_process_identity(321, proc_root)[1], f"linux:{boot_id}:12345")
        stat.write_bytes(("321 (mock) S " + "0 " * 18 + "12346 0").encode())
        self.assertTrue(agent_run.linux_process_identity(321, proc_root)[1].endswith(":12346"))
        stat.write_bytes(("321 (mock) Z " + "0 " * 18 + "12346 0").encode())
        self.assertEqual(agent_run.linux_process_identity(321, proc_root)[0], "gone")
        stat.write_bytes(b"invalid stat")
        self.assertEqual(agent_run.linux_process_identity(321, proc_root), ("unknown", None))
        stat.write_bytes(b"\xff")
        self.assertEqual(agent_run.linux_process_identity(321, proc_root), ("unknown", None))
        stat.unlink()
        self.assertEqual(agent_run.linux_process_identity(321, proc_root), ("gone", None))
        boot.unlink()
        self.assertEqual(agent_run.linux_process_identity(321, proc_root), ("unknown", None))

    def test_read_failure_is_unknown_instead_of_dead(self) -> None:
        with patch.object(Path, "read_text", side_effect=PermissionError("test denied")):
            self.assertEqual(agent_run.linux_process_identity(321, self.cwd), ("unknown", None))

    def test_identity_status_separates_reused_unknown_and_dead_processes(self) -> None:
        marker = "linux:12345678-1234-1234-1234-123456789abc:12345"
        turn = {"pid": 321, "pid_started": marker}
        with patch.object(agent_run, "probe_process", return_value=("alive", marker)):
            self.assertEqual(agent_run.process_status(turn), "owned")
            self.assertEqual(agent_run.process_status({**turn, "pid_started": "Mon Oct 19 10:00:00 2026"}), "unknown")
        with patch.object(agent_run, "probe_process", return_value=("alive", marker + "6")):
            self.assertEqual(agent_run.process_status(turn), "foreign")
        with patch.object(agent_run, "probe_process", return_value=("gone", None)):
            self.assertEqual(agent_run.process_status(turn), "gone")
            self.assertEqual(agent_run.process_status({**turn, "pid_started": "legacy seconds"}), "unknown")
        with patch.object(agent_run, "probe_process", return_value=("unknown", None)):
            self.assertEqual(agent_run.process_status(turn), "unknown")

    def test_unsupported_platform_refuses_before_launch(self) -> None:
        with patch.object(agent_run, "probe_process", return_value=("unknown", None)), \
             patch.object(agent_run.subprocess, "Popen") as spawn:
            args = argparse.Namespace(cli="codex", runs_dir=str(self.runs), timeout=1, access="read-only")
            with self.assertRaisesRegex(agent_run.Refused, "process identity"):
                agent_run.cmd_start(args)
            spawn.assert_not_called()
        self.assertFalse(self.runs.exists())

    def test_unknown_identity_cancel_leaves_record_unchanged(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        meta["turns"][0].update(state="launched", pid=os.getpid(), pid_started="legacy seconds")
        agent_run.write_json(root / "meta.json", meta)
        before = (root / "meta.json").read_bytes()
        resumed = self.resume(info["run_id"])
        self.assertEqual(resumed.returncode, 2)
        self.assertIn("identity", resumed.stderr.decode())
        with patch.object(agent_run, "process_status", return_value="unknown", create=True), \
             patch.object(agent_run, "stop_tree") as stop:
            with self.assertRaisesRegex(agent_run.Refused, "identity"):
                agent_run.cmd_cancel(argparse.Namespace(run_id=info["run_id"], runs_dir=str(self.runs)))
            stop.assert_not_called()
            status = agent_run.summary(root)
        self.assertEqual(status["process_status"], "unknown")
        self.assertIsNone(status["process_alive"])
        self.assertEqual((root / "meta.json").read_bytes(), before)

    def test_stop_never_signals_a_foreign_or_unknown_process(self) -> None:
        with patch.object(agent_run.subprocess, "run") as taskkill, \
             patch.object(agent_run.os, "killpg", create=True) as killpg:
            with patch.object(agent_run, "process_status", return_value="unknown"):
                with self.assertRaisesRegex(agent_run.Refused, "identity"):
                    agent_run.stop_tree(os.getpid(), "legacy")
            for status in ("gone", "foreign"):
                with patch.object(agent_run, "process_status", return_value=status):
                    agent_run.stop_tree(os.getpid(), "legacy")
            taskkill.assert_not_called()
            killpg.assert_not_called()

    def test_identity_lost_after_stop_is_not_successful_cancellation(self) -> None:
        info = json.loads(self.start().stdout)
        root = self.only_run()
        meta = self.meta(root)
        meta["turns"][0].update(state="launched", pid=os.getpid(), pid_started=agent_run.start_marker(os.getpid()))
        agent_run.write_json(root / "meta.json", meta)
        with patch.object(agent_run, "process_status", side_effect=["owned", "unknown", "unknown"]), \
             patch.object(agent_run, "stop_tree"):
            with self.assertRaisesRegex(agent_run.Refused, "cancellation failed"):
                agent_run.cmd_cancel(argparse.Namespace(run_id=info["run_id"], runs_dir=str(self.runs)))
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "launched")
        self.assertIn("unknown", turn["cancel_error"])


class LifecycleBoundaryTest(Harness):
    def prepare(self) -> tuple[Path, dict]:
        root = self.runs / "case"
        root.mkdir(parents=True)
        meta = {"run_id": "case", "cli": "claude", "adapter": copy.deepcopy(BUNDLED["claude"]),
                "executable": [sys.executable, str(self.fake)], "cwd": str(self.cwd), "access": "read-only",
                "session_id": "00000000-0000-4000-8000-000000000001", "model": None, "turns": []}
        agent_run.write_json(root / "meta.json", meta)
        return root, meta

    def test_cancel_abandons_a_created_turn_without_a_pid_and_refuses_a_late_host(self) -> None:
        root, meta = self.prepare()
        meta["turns"] = [{"number": 1, "state": "created", "created_at": agent_run.now()}]
        agent_run.write_json(root / "meta.json", meta)
        args = argparse.Namespace(run_id=root.name, runs_dir=str(self.runs))
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(agent_run, "stop_tree") as stop, contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            self.assertEqual(agent_run.cmd_cancel(args), 0)
            stop.assert_not_called()
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "abandoned")
        self.assertTrue(turn["abandoned_at"])
        self.assertIs(turn["launch_unconfirmed"], True)
        self.assertEqual(json.loads(stdout.getvalue())["state"], "abandoned")
        self.assertIn("a CLI process may still be running untracked", stderr.getvalue())
        with patch.object(agent_run.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(agent_run.Refused, "already abandoned"):
                agent_run.cmd_host(args)
            popen.assert_not_called()
        self.assertEqual(self.meta(root)["turns"][0], turn)
        watched = self.run_script("watch", "--runs-dir", str(self.runs))
        self.assertEqual(watched.returncode, 0)
        self.assertIn(b"no active headless runs", watched.stdout)

    def test_cancel_refuses_a_created_turn_with_a_pid_but_no_identity(self) -> None:
        root, meta = self.prepare()
        meta["turns"] = [{"number": 1, "state": "created", "pid": os.getpid()}]
        agent_run.write_json(root / "meta.json", meta)
        with patch.object(agent_run, "stop_tree") as stop:
            with self.assertRaisesRegex(agent_run.Refused, "process identity is unknown"):
                agent_run.cmd_cancel(argparse.Namespace(run_id=root.name, runs_dir=str(self.runs)))
            stop.assert_not_called()
        self.assertEqual(self.meta(root), meta)

    def test_cancel_waits_for_pid_publication_and_never_abandons_a_starting_child(self) -> None:
        root, meta = self.prepare()
        entering_spawn, release_spawn, cancelling, cancelled = (threading.Event() for _ in range(4))
        errors, results = [], []
        real_popen = subprocess.Popen

        def pause_spawn(argv, *args, **kwargs):
            if str(self.fake) in argv:
                entering_spawn.set()
                if not release_spawn.wait(10):
                    raise RuntimeError("fixture launch was not released")
            return real_popen(argv, *args, **kwargs)

        def run():
            try:
                results.append(agent_run.run_turn(root, meta, "start", PROMPT, 10))
            except BaseException as exc:
                errors.append(exc)

        def cancel():
            try:
                cancelling.set()
                agent_run.cmd_cancel(argparse.Namespace(run_id="case", runs_dir=str(self.runs)))
            except BaseException as exc:
                errors.append(exc)
            finally:
                cancelled.set()

        with patch.dict(os.environ, self.env("claude", "hang")), patch.object(agent_run.subprocess, "Popen", side_effect=pause_spawn), patch("builtins.print"):
            runner = threading.Thread(target=run)
            canceller = threading.Thread(target=cancel)
            runner.start()
            try:
                self.assertTrue(entering_spawn.wait(10))
                canceller.start()
                self.assertTrue(cancelling.wait(10))
                self.assertFalse(cancelled.wait(0.2), "cancel crossed the launch/PID publication boundary")
            finally:
                release_spawn.set()
                runner.join(20)
                if canceller.ident is not None:
                    canceller.join(20)
        self.assertFalse(runner.is_alive())
        self.assertFalse(canceller.is_alive())
        self.assertFalse(errors, errors)
        self.assertEqual(results, [1])
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "cancelled")
        self.assertFalse(agent_run.owned_and_alive(turn))

    def test_interruption_stops_and_reaps_the_owned_child(self) -> None:
        root, meta = self.prepare()
        real_sleep = time.sleep

        def interrupt_wait(seconds):
            if seconds == 0.1:
                raise KeyboardInterrupt()
            real_sleep(seconds)

        with patch.dict(os.environ, self.env("claude", "hang")), patch.object(agent_run.time, "sleep", side_effect=interrupt_wait):
            with self.assertRaises(KeyboardInterrupt):
                agent_run.run_turn(root, meta, "start", PROMPT, 10)
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "interrupted")
        self.assertFalse(agent_run.owned_and_alive(turn))

    def test_launch_failure_records_a_terminal_error(self) -> None:
        root, meta = self.prepare()
        with patch.object(agent_run.subprocess, "Popen", side_effect=OSError("fixture launch failure")):
            self.assertEqual(agent_run.run_turn(root, meta, "start", PROMPT, 10), 1)
        turn = self.meta(root)["turns"][0]
        self.assertEqual(turn["state"], "launch-failed")
        self.assertIn("fixture launch failure", turn["error"])
        self.assertNotIn("pid", turn)

    def test_stale_turn_snapshot_cannot_launch_a_duplicate(self) -> None:
        root, stale = self.prepare()
        fresh = copy.deepcopy(stale)
        fresh["turns"] = [{"number": 1, "state": "exited"}]
        agent_run.write_json(root / "meta.json", fresh)
        with patch.object(agent_run.subprocess, "Popen") as launch:
            with self.assertRaises(agent_run.Refused):
                agent_run.run_turn(root, stale, "start", PROMPT, 10)
            launch.assert_not_called()

    def test_summary_waits_for_a_record_writer(self) -> None:
        root, meta = self.prepare()
        started, done = threading.Event(), threading.Event()
        snapshots = []

        def read():
            started.set()
            snapshots.append(agent_run.summary(root))
            done.set()

        reader = threading.Thread(target=read)
        try:
            with agent_run.record_lock(root):
                reader.start()
                self.assertTrue(started.wait(5))
                self.assertFalse(done.wait(0.2), "reader ignored the metadata lock")
                meta["outcomes"] = [{"outcome": "note", "note": "published"}]
                agent_run.write_json(root / "meta.json", meta)
        finally:
            reader.join(5)
        self.assertTrue(done.is_set())
        self.assertEqual(snapshots[0]["outcomes"][0]["note"], "published")


class SafetyRegressionTest(unittest.TestCase):
    def adapter(self, **fields) -> dict:
        return {**copy.deepcopy(UserAdapterTest.PLAIN), **fields}

    def test_malformed_schema_is_reported_without_crashing(self) -> None:
        for fields in ({"session": "bad"}, {"output": None}, {"name": []}, {"help": [{}]},
                       {"resume_access": {"read-only": "bad"}}, {"output": {"format": "jsonl", "final": {}}}):
            with self.subTest(fields=fields):
                self.assertTrue(agent_run.validate_adapter(self.adapter(**fields)))

    def test_help_and_per_access_environment_cannot_hide_bypass_flags(self) -> None:
        for fields in (
            {"help": [{"args": ["--dangerously-skip-permissions"], "flags": []}]},
            {"help": [{"args": ["run"], "flags": []}]},
            {"access_env": {"read-only": {"MODE": "YoLo"}}},
            {"env": {"CONFIG": '{"mode":"yo\\u006co"}'}},
            {"start": ["--approval-mode=YOLO", "{access}"]},
            {"start": ["--allow-all-tools", "{access}"]},
            {"start": ["--no-sandbox", "{access}"]},
            {"start": ["--sandbox", "disabled", "{access}"]},
            {"start": ["-y", "{access}"]},
            {"env": {"COPILOT_ALLOW_ALL": "true"}},
            {"env": {"CONFIG": '{"skipPermissions":true}'}},
            {"start": ["{access}", "prefix{access}"]},
            {"start": ["--print"]},
        ):
            with self.subTest(fields=fields):
                self.assertTrue(agent_run.validate_adapter(self.adapter(**fields)))

    def test_documented_native_write_is_available_without_claiming_verification(self) -> None:
        adapter = self.adapter(access={"read-only": ["--plan"], "native-write": ["--edit"]})
        self.assertEqual(agent_run.validate_adapter(adapter), [])
        self.assertEqual(agent_run.render(adapter, "start", "native-write", "/w", None, None, None), ["-p", "--edit"])

    def test_render_rejects_option_injection_and_does_not_expand_inserted_values(self) -> None:
        adapter = copy.deepcopy(BUNDLED["codex"])
        with self.assertRaises(agent_run.Refused):
            agent_run.render(adapter, "resume", "read-only", "/w", None, "--dangerously-bypass-approvals-and-sandbox", None)
        with self.assertRaises(agent_run.Refused):
            agent_run.render(adapter, "start", "read-only", "/w", "--yolo", "sid", None)
        argv = agent_run.render(adapter, "start", "read-only", "/w/{model}", "chosen", "sid", None)
        self.assertIn("/w/{model}", argv)

    def test_model_template_cannot_build_a_forbidden_option(self) -> None:
        for template, model in ((["--approval-mode={model}"], "yolo"), (["--sandbox", "{model}"], "disabled"),
                                (["-{model}"], "y")):
            with self.subTest(template=template):
                adapter = self.adapter(model=template, start=["{access}", "{model}"])
                with self.assertRaises(agent_run.Refused):
                    agent_run.render(adapter, "start", "read-only", "/w", model, None, None)

    def test_embedded_model_placeholders_and_unpassed_sessions_are_invalid(self) -> None:
        for fields in (
            {"start": ["{access}", "--model={model}"]},
            {"session": {"source": "preassign"}, "resume": ["{access}"]},
            {"model": ["--model", "{cwd}"]},
        ):
            with self.subTest(fields=fields):
                self.assertTrue(agent_run.validate_adapter(self.adapter(**fields)))

    def test_effort_templates_must_be_whole_tokens_with_named_levels(self) -> None:
        for fields in (
            {"start": ["{access}", "--effort={effort}"], "effort": ["--effort", "{effort}"], "efforts": ["high"]},
            {"start": ["{access}", "{effort}"], "effort": ["--effort", "{effort}"]},
            {"start": ["{access}", "{effort}"], "effort": ["--effort", "{effort}"], "efforts": ["High!"]},
            {"start": ["{access}", "{effort}"], "effort": ["--effort", "{model}"], "efforts": ["high"]},
            {"efforts": ["high"]},
        ):
            with self.subTest(fields=fields):
                self.assertTrue(agent_run.validate_adapter(self.adapter(**fields)))
        valid = self.adapter(start=["{access}", "{effort}"], effort=["--effort", "{effort}"], efforts=["high"])
        self.assertEqual(agent_run.validate_adapter(valid), [])

    def test_failed_help_is_not_a_successful_preflight(self) -> None:
        entry = {"adapter": self.adapter(), "path": "test", "source": "test", "overrides_bundled": False}
        results = [subprocess.CompletedProcess([], 0, b"v1", b""), subprocess.CompletedProcess([], 7, b"--print", b"")]
        with patch.object(agent_run.subprocess, "run", side_effect=results):
            self.assertFalse(agent_run.check(entry, ["fake"])["ok"])

    def test_extract_skips_empty_text_parts_and_non_text_payloads(self) -> None:
        events = [{"blocks": [{"type": "thinking"}], "fallback": "answer"}]
        self.assertEqual(agent_run.extract(events, {"field": ["blocks", "fallback"]}), "answer")
        self.assertIsNone(agent_run.extract([{"x": [{"type": "text", "text": 7}]}], {"field": "x"}))

    def test_cancel_cannot_be_lost_between_record_read_and_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            agent_run.write_json(root / "meta.json", {"turns": [{"state": "launched"}]})
            loaded, release, cancelling, cancelled = (threading.Event() for _ in range(4))
            original = agent_run.load_meta
            errors = []

            def controlled_load(path):
                meta = original(path)
                if threading.current_thread().name == "finish":
                    loaded.set()
                    if not release.wait(5):
                        raise RuntimeError("test did not release the writer")
                return meta

            def update(state):
                try:
                    if state == "cancelled":
                        cancelling.set()
                    agent_run.update_turn(root, 1, state=state)
                except Exception as exc:
                    errors.append(exc)
                finally:
                    if state == "cancelled":
                        cancelled.set()

            with patch.object(agent_run, "load_meta", side_effect=controlled_load):
                finish = threading.Thread(target=update, args=("exited",), name="finish")
                cancel = threading.Thread(target=update, args=("cancelled",), name="cancel")
                finish.start()
                try:
                    self.assertTrue(loaded.wait(5))
                    cancel.start()
                    self.assertTrue(cancelling.wait(5))
                    # The writer holding the lock must publish before another update can read.
                    self.assertFalse(cancelled.wait(0.2), "record updates interleaved")
                finally:
                    release.set()
                    finish.join(5)
                    if cancel.ident is not None:
                        cancel.join(5)
            self.assertFalse(errors)
            self.assertEqual(original(root)["turns"][0]["state"], "exited")
            agent_run.write_json(root / "meta.json", {"turns": [{"state": "cancelling"}]})
            agent_run.update_turn(root, 1, state="session-known")
            self.assertEqual(original(root)["turns"][0]["state"], "cancelling")
            agent_run.update_turn(root, 1, state="cancelled")
            agent_run.update_turn(root, 1, state="exited")
            self.assertEqual(original(root)["turns"][0]["state"], "cancelled")


class PrivateRecordsTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_new_run_directories_and_files_are_private(self) -> None:
        import stat
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp) / "runs" / "run"
            turn_dir = run_dir / "turns" / "1"
            agent_run.private_mkdir(run_dir.parent, exist_ok=True)
            agent_run.private_mkdir(turn_dir)
            agent_run.private_write(turn_dir / "prompt.md", b"private brief")
            with agent_run.private_open(turn_dir / "events.jsonl", "wb") as handle:
                handle.write(b"{}")
            with agent_run.private_open(turn_dir / "stderr.log", "wb") as handle:
                handle.write(b"")
            agent_run.write_json(run_dir / "meta.json", {"turns": []})
            with agent_run.record_lock(run_dir):
                pass
            for directory in (run_dir.parent, run_dir, turn_dir.parent, turn_dir):
                self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
            for path in (turn_dir / "prompt.md", turn_dir / "events.jsonl", turn_dir / "stderr.log", run_dir / "meta.json", run_dir / ".lock"):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


class ReliabilityContractTest(Harness):
    def test_opencode_pins_build_and_applies_permissions_at_agent_level(self) -> None:
        adapter = BUNDLED["opencode"]
        for access in ("read-only", "native-write"):
            with self.subTest(access=access):
                environment = agent_run.child_environment(adapter, access, ".")
                self.assertEqual(environment["OPENCODE_CONFIG_PROJECT_DISABLE"], "1")
                config = json.loads(environment["OPENCODE_CONFIG_CONTENT"])
                self.assertEqual(config["agent"]["build"]["permission"], config["permission"])
                self.assertEqual(config["permission"]["*"], "deny")
                self.assertEqual(config["permission"].get("edit", "deny"), "allow" if access == "native-write" else "deny")
                for kind in ("start", "resume"):
                    argv = agent_run.render(adapter, kind, access, "/w", None, "sid", None)
                    self.assertEqual(argv[argv.index("--agent") + 1], "build")
        self.assertIn("--agent", adapter["help"][0]["flags"])
        self.assertEqual(adapter["resume_contract"], "opencode-build-permissions-v2")

    def test_resume_contract_rejects_old_runs_before_any_mutation(self) -> None:
        for saved_marker in (None, "old-policy"):
            with self.subTest(saved_marker=saved_marker):
                current = copy.deepcopy(BUNDLED["claude"])
                self.write_adapter(current)
                result = self.start("claude")
                self.assertEqual(result.returncode, 0, result.stderr)
                info = json.loads(result.stdout)
                run_dir = Path(info["run_dir"])
                meta = self.meta(run_dir)
                if saved_marker is not None:
                    meta["adapter"]["resume_contract"] = saved_marker
                agent_run.write_json(run_dir / "meta.json", meta)
                before = (run_dir / "meta.json").read_bytes()
                calls = len(self.calls())
                current["resume_contract"] = "new-policy"
                self.write_adapter(current)
                refused = self.resume(info["run_id"], "claude")
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("resume_contract", refused.stderr.decode("utf-8", "replace"))
                self.assertEqual((run_dir / "meta.json").read_bytes(), before)
                self.assertEqual(len(self.calls()), calls)
                status = json.loads(self.run_script("status", info["run_id"], "--runs-dir", str(self.runs)).stdout)
                self.assertIn("resume_contract", status["disabled_reason"])
                self.assertNotIn("interactive_resume", status)

    def test_matching_resume_contract_keeps_the_saved_snapshot(self) -> None:
        adapter = copy.deepcopy(BUNDLED["claude"])
        adapter["resume_contract"] = "policy-v1"
        self.write_adapter(adapter)
        result = self.start("claude")
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(result.stdout)
        adapter["notes"] = "current declaration is not the saved snapshot"
        self.write_adapter(adapter)
        resumed = self.resume(info["run_id"], "claude")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertNotEqual(self.meta(Path(info["run_dir"]))["adapter"].get("notes"), adapter["notes"])

    def test_resume_refuses_legacy_workspace_write_when_the_adapter_dropped_it(self) -> None:
        for cli in ("pi", "qwen"):
            with self.subTest(cli=cli):
                old = copy.deepcopy(BUNDLED[cli])
                old["access"]["workspace-write"] = old["access"].pop("native-write")
                self.write_adapter(old)
                launch = self.start(cli, "ok", "workspace-write")
                self.assertEqual(launch.returncode, 0, launch.stderr)
                info = json.loads(launch.stdout)
                run_dir = Path(info["run_dir"])
                before = (run_dir / "meta.json").read_bytes()
                calls = len(self.calls())
                self.write_adapter(BUNDLED[cli])
                refused = self.resume(info["run_id"], cli)
                self.assertEqual(refused.returncode, 2, refused.stderr)
                err = refused.stderr.decode("utf-8", "replace")
                self.assertIn("no longer offers workspace-write", err)
                self.assertIn(f"agent_run.py start {cli} --cwd", err)
                self.assertEqual((run_dir / "meta.json").read_bytes(), before)
                self.assertEqual(len(self.calls()), calls)
                status = json.loads(self.run_script("status", info["run_id"], "--runs-dir", str(self.runs)).stdout)
                self.assertIn("no longer offers workspace-write", status["disabled_reason"])
                self.assertNotIn("interactive_resume", status)

    def test_resume_refuses_a_removed_contract_even_on_read_only(self) -> None:
        self.write_adapter({**BUNDLED["claude"], "resume_contract": "policy-v1"})
        launch = self.start("claude")
        self.assertEqual(launch.returncode, 0, launch.stderr)
        info = json.loads(launch.stdout)
        run_dir = Path(info["run_dir"])
        before = (run_dir / "meta.json").read_bytes()
        self.write_adapter(BUNDLED["claude"])
        refused = self.resume(info["run_id"], "claude")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        err = refused.stderr.decode("utf-8", "replace")
        self.assertIn("resume_contract", err)
        self.assertIn("agent_run.py start claude --cwd", err)
        self.assertEqual((run_dir / "meta.json").read_bytes(), before)
        self.assertEqual(len(self.calls()), 1)

    def test_resume_refuses_changed_workspace_write_settings_without_contract_markers(self) -> None:
        result = self.start("claude", "ok", "workspace-write")
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(result.stdout)
        current = copy.deepcopy(BUNDLED["claude"])
        current["access"]["workspace-write"] = ["--permission-mode", "plan"]
        self.write_adapter(current)
        refused = self.resume(info["run_id"], "claude")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("workspace-write resume settings differ", refused.stderr.decode("utf-8", "replace"))
        self.assertEqual(len(self.calls()), 1)

    def test_unchanged_workspace_write_can_resume_without_contract_markers(self) -> None:
        result = self.start("claude", "ok", "workspace-write")
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(result.stdout)
        resumed = self.resume(info["run_id"], "claude")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertEqual(len(self.calls()), 2)
        self.assertIn("acceptEdits", self.calls()[-1]["argv"])

    def test_resume_contract_shape_is_validated(self) -> None:
        for value in (None, "", " ", 1, "bad\0marker"):
            with self.subTest(value=value):
                problems = agent_run.validate_adapter({**BUNDLED["claude"], "resume_contract": value})
                self.assertTrue(any("resume_contract" in problem for problem in problems), problems)

    def test_interactive_resume_uses_the_recorded_executable_argv(self) -> None:
        result = self.start("claude")
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(result.stdout)
        self.assertEqual(info["interactive_resume"]["argv"][:2], [sys.executable, str(self.fake.resolve())])
        for executable in (["D:/tools/custom.cmd"], ["D:/tools/custom.bat"]):
            meta = {"adapter": BUNDLED["claude"], "executable": executable}
            self.assertEqual(agent_run.interactive_argv(meta, "sid")[:len(executable)], executable)
        self.assertEqual(agent_run.interactive_argv({"adapter": BUNDLED["claude"]}, "sid")[0], "claude")

    def test_show_accepts_an_executable_without_invoking_it(self) -> None:
        result = self.run_script("show", "claude", "--access", "read-only", "--executable", str(self.fake))
        self.assertEqual(result.returncode, 0, result.stderr)
        shown = json.loads(result.stdout)
        self.assertEqual(shown["start"][:2], [sys.executable, str(self.fake.resolve())])
        self.assertEqual(shown["resume"][:2], [sys.executable, str(self.fake.resolve())])
        self.assertFalse(self.log.exists())


class CommandHelpTest(Harness):
    def test_subcommand_help_explains_purpose_defaults_and_exit_codes(self) -> None:
        for command in ("list", "show", "check", "start", "open", "resume", "watch", "wait", "runs",
                        "_host", "_turn", "status", "cancel", "record"):
            with self.subTest(command=command):
                result = self.run_script(command, "--help")
                self.assertEqual(result.returncode, 0)
                out = result.stdout.decode("utf-8")
                self.assertIn("Exit codes", out)
                self.assertIn("RUMO_AGENT_RUNS_DIR", out)
        out = self.run_script("runs", "--help").stdout.decode("utf-8")
        self.assertIn("default 20", out)
        out = self.run_script("start", "--help").stdout.decode("utf-8")
        self.assertIn("CLI default", out)


if __name__ == "__main__":
    unittest.main()
