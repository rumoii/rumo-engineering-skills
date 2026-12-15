#!/usr/bin/env python3
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import tempfile
import queue
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import importlib.util


SCRIPT_PATH = Path(__file__).with_name("app_server_review.py")
SPEC = importlib.util.spec_from_file_location("app_server_review", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
app_server_review = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = app_server_review
SPEC.loader.exec_module(app_server_review)

READ_ONLY_CONFIRMED = {"sandbox": {"type": "readOnly"}, "approvalPolicy": "never"}


def turn(turn_id: str, status: str, items: list[dict]) -> dict:
    return {
        "id": turn_id,
        "status": status,
        "itemsView": "full",
        "completedAt": 1 if status == "completed" else None,
        "items": items,
    }


def thread_response(*turns: dict) -> dict:
    return {"thread": {"status": {"type": "active"}, "turns": list(turns)}}


class FakeClient:
    def __init__(self, responses: list[dict]) -> None:
        self.responses = queue.Queue()
        for response in responses:
            self.responses.put(response)
        self.notifications: queue.Queue[dict] = queue.Queue()
        self.proc = SimpleNamespace(poll=lambda: None)

    def request(self, method: str, params: dict | None = None) -> dict:
        if method != "thread/read":
            raise AssertionError(f"unexpected method: {method}")
        try:
            return self.responses.get_nowait()
        except queue.Empty:
            return thread_response(turn("review-turn", "inProgress", [{"id": "item-1", "type": "userMessage"}]))


class ExtractPollSnapshotTest(unittest.TestCase):
    def test_extracts_final_review_from_exact_turn(self) -> None:
        response = thread_response(
            turn("review-turn", "completed", [{"id": "item-1", "type": "exitedReviewMode", "review": "No findings."}])
        )

        snapshot = app_server_review.extract_poll_snapshot(response, "review-turn")

        self.assertEqual(snapshot.review, "No findings.")
        self.assertEqual(snapshot.final_turn["id"], "review-turn")
        self.assertTrue(snapshot.diagnostics["exactTurnMatched"])

    def test_uses_latest_turn_when_review_start_turn_id_is_not_in_history(self) -> None:
        response = thread_response(
            turn("old-turn", "completed", [{"id": "item-old", "type": "agentMessage", "text": "old"}]),
            turn("actual-review-turn", "inProgress", [{"id": "item-new", "type": "agentMessage", "text": "running"}]),
        )

        snapshot = app_server_review.extract_poll_snapshot(response, "review-start-turn")

        self.assertIsNone(snapshot.review)
        self.assertIsNone(snapshot.final_turn)
        self.assertFalse(snapshot.diagnostics["exactTurnMatched"])
        self.assertEqual(snapshot.diagnostics["polledTurnStatus"], "inProgress")

    def test_marks_latest_fallback_turn_final_only_when_latest_is_done(self) -> None:
        response = thread_response(
            turn("old-turn", "completed", [{"id": "item-old", "type": "agentMessage", "text": "old"}]),
            turn("actual-review-turn", "completed", [{"id": "item-new", "type": "agentMessage", "text": "done"}]),
        )

        snapshot = app_server_review.extract_poll_snapshot(response, "review-start-turn")

        self.assertEqual(snapshot.final_turn["id"], "actual-review-turn")
        self.assertFalse(snapshot.diagnostics["exactTurnMatched"])


class WaitForReviewTest(unittest.TestCase):
    def test_recovers_review_by_polling_when_notifications_do_not_complete(self) -> None:
        client = FakeClient(
            [
                thread_response(turn("review-turn", "inProgress", [{"id": "item-1", "type": "userMessage"}])),
                thread_response(
                    turn(
                        "review-turn",
                        "completed",
                        [{"id": "item-2", "type": "exitedReviewMode", "review": "No blocking findings."}],
                    )
                ),
            ]
        )

        review, final_turn = app_server_review.wait_for_review(
            client,
            "thread-1",
            "review-turn",
            timeout=5,
            idle_timeout=5,
            min_wait_before_idle=0,
            poll_interval=1,
            progress=False,
            progress_interval=1,
            show_intermediate=False,
            intermediate_max_chars=4000,
        )

        self.assertEqual(review, "No blocking findings.")
        self.assertEqual(final_turn["status"], "completed")

    def test_noise_notifications_do_not_reset_idle_timer(self) -> None:
        client = FakeClient([thread_response(turn("review-turn", "inProgress", [{"id": "item-1", "type": "userMessage"}]))])
        for _ in range(20):
            client.notifications.put({"method": "model/verification", "params": {"status": "ok"}})

        started = time.monotonic()
        with patch.object(app_server_review, "print_progress", lambda _message: None):
            with self.assertRaises(app_server_review.ReviewWaitError) as raised:
                app_server_review.wait_for_review(
                    client,
                    "thread-1",
                    "review-turn",
                    timeout=5,
                    idle_timeout=1,
                    min_wait_before_idle=0,
                    poll_interval=1,
                    progress=True,
                    progress_interval=1,
                    show_intermediate=False,
                    intermediate_max_chars=4000,
                )

        self.assertLess(time.monotonic() - started, 3)
        self.assertIn("no app-server review progress", str(raised.exception))


class BlockingVerdictTest(unittest.TestCase):
    def test_verdicts(self) -> None:
        cases = {
            "No findings.": False,
            "No blocking findings.": False,
            "No P0/P1/P2 issues found.": False,
            "没有发现严重问题。": False,
            "The change looks correct; nothing blocking.": False,
            "- [P1] Refund can exceed paid total — src/refund.py:42-48\n  The limit check runs after the insert.": True,
            "Review comment:\n\n- [P3] Rename the helper for clarity — src/util.py:10": False,
            "No blocking findings.\n- [P3] Consider a clearer name — a.py:3": False,
            "- [P3] Rename the blocking helper — a.py:3": False,
            "critical bug remains\n- [P3] Consider a clearer name — a.py:3": True,
            "- [P3] Consider a clearer name — a.py:3\nA critical bug remains.": True,
            "1. **P2** Race between cancel and completion — worker.py:88": True,
            "Found a critical bug in the auth check.": True,
            "No P1 issues, but a critical race remains in the scheduler.": True,
            "发现一个严重问题：取消后任务仍在运行。": True,
            "连接无法释放是严重问题。": True,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertIs(app_server_review.has_blocking_finding(text), expected)


class LaneLaunchTest(unittest.TestCase):
    def test_gbk_console_preserves_the_complete_review(self) -> None:
        review = "- [P1] Missing 🧭 heading.\n  Restore the heading."
        item = {"id": "item-1", "type": "exitedReviewMode", "review": review}
        replies = {
            "initialize": {},
            "thread/start": {"thread": {"id": "thread-1"}, **READ_ONLY_CONFIRMED},
            "review/start": {"turn": {"id": "review-turn"}},
            "thread/read": thread_response(turn("review-turn", "completed", [item])),
            "thread/archive": {},
        }
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory) / "fake_server.py"
            launcher.write_text(
                "import json, sys\n"
                f"replies = {replies!r}\n"
                "for line in sys.stdin:\n"
                "    request = json.loads(line)\n"
                "    if 'id' in request:\n"
                "        reply = replies[request['method']]\n"
                "        print(json.dumps({'id': request['id'], 'result': reply}), flush=True)\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--executable", str(launcher),
                 "--target", "custom", "--instructions", "Check 🧭 headings.", "--json"],
                cwd=directory, env={**os.environ, "PYTHONIOENCODING": "gbk"},
                capture_output=True, encoding="utf-8", timeout=15,
            )

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["review"], review)
        self.assertIn("Check 🧭 headings.", result.stderr)

    def invoke(self, extra: list[str], *, thread_policy: dict | None = None):
        proc = Mock()
        client = Mock()
        client.stderr_lines = []
        replies = {
            "thread/start": {"thread": {"id": "thread-1"}, **(READ_ONLY_CONFIRMED if thread_policy is None else thread_policy)},
            "review/start": {"turn": {"id": "turn-1"}},
        }
        client.request.side_effect = lambda method, params=None: replies.get(method, {})
        with patch.object(sys, "argv", ["app_server_review.py", "--quiet-progress", *extra]), \
                patch.object(app_server_review.subprocess, "Popen", return_value=proc) as popen, \
                patch.object(app_server_review, "AppServerClient", return_value=client), \
                patch.object(app_server_review, "wait_for_review", return_value=("No findings.", {"status": "completed"})), \
                contextlib.redirect_stdout(io.StringIO()):
            code = app_server_review.main()
        return code, popen, client

    def test_named_launcher_and_effort_reach_the_real_main_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            for suffix in (".py", ".cmd", ".bat"):
                with self.subTest(suffix=suffix):
                    launcher = Path(directory) / ("custom launcher" + suffix)
                    launcher.write_text("", encoding="utf-8")
                    code, popen, client = self.invoke(["--executable", str(launcher), "--model", "named-model", "--effort", "high"])
                    expected = [sys.executable, str(launcher.resolve())] if suffix == ".py" else [str(launcher.resolve())]
                    self.assertEqual(code, 0)
                    self.assertEqual(popen.call_args.args[0], [*expected, "app-server", "--stdio"])
                    start = next(call.args[1] for call in client.request.call_args_list if call.args[0] == "thread/start")
                    self.assertEqual(start["model"], "named-model")
                    self.assertEqual(start["config"], {"model_reasoning_effort": "high"})
                    self.assertEqual(start["sandbox"], "read-only")
                    self.assertEqual(start["approvalPolicy"], "never")
                    self.assertTrue(any(call.args[0] == "review/start" for call in client.request.call_args_list))

    def test_default_launch_keeps_the_existing_protocol(self) -> None:
        code, popen, client = self.invoke([])
        self.assertEqual(code, 0)
        self.assertEqual(popen.call_args.args[0], ["codex", "app-server", "--stdio"])
        start = next(call.args[1] for call in client.request.call_args_list if call.args[0] == "thread/start")
        self.assertNotIn("config", start)

    def test_workspace_write_requests_the_same_policy_with_a_different_sandbox(self) -> None:
        default_code, _, default_client = self.invoke([])
        code, _, client = self.invoke(
            ["--sandbox", "workspace-write"],
            thread_policy={"sandbox": {"type": "workspaceWrite"}, "approvalPolicy": "never"},
        )
        default = next(call.args[1] for call in default_client.request.call_args_list if call.args[0] == "thread/start")
        start = next(call.args[1] for call in client.request.call_args_list if call.args[0] == "thread/start")
        self.assertEqual((default_code, code), (0, 0))
        self.assertEqual(default["sandbox"], "read-only")
        self.assertEqual(start, {**default, "sandbox": "workspace-write"})
        self.assertEqual(default["approvalPolicy"], "never")
        self.assertIn("review/start", [call.args[0] for call in client.request.call_args_list])

    def test_default_sandbox_is_read_only_and_requires_confirmation(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            code, _, client = self.invoke([], thread_policy={})
        start = next(call.args[1] for call in client.request.call_args_list if call.args[0] == "thread/start")
        self.assertEqual(start["sandbox"], "read-only")
        self.assertEqual(code, 1)
        self.assertIn("read-only sandbox with approvalPolicy=never", stderr.getvalue())
        self.assertNotIn("review/start", [call.args[0] for call in client.request.call_args_list])

    def test_read_only_refuses_to_review_without_confirmed_policy(self) -> None:
        for thread_policy in (
            {"sandbox": {"type": "workspaceWrite"}, "approvalPolicy": "never"},
            {"sandbox": {"type": "readOnly"}, "approvalPolicy": "on-request"},
            {},
        ):
            with self.subTest(thread_policy=thread_policy), contextlib.redirect_stderr(io.StringIO()) as stderr:
                code, _, client = self.invoke(["--sandbox", "read-only"], thread_policy=thread_policy)
                self.assertEqual(code, 1)
                self.assertIn("read-only sandbox with approvalPolicy=never", stderr.getvalue())
                self.assertNotIn("review/start", [call.args[0] for call in client.request.call_args_list])


class OfflineReviewCliTest(unittest.TestCase):
    def run_cli(self, directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "TMPDIR": str(directory), "TEMP": str(directory), "TMP": str(directory)}
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args], cwd=directory, env=env,
            capture_output=True, encoding="utf-8", timeout=10,
        )

    def run_fake_server(self, directory: Path, *, exit_on: str | None) -> subprocess.CompletedProcess[str]:
        launcher = directory / "fake_server.py"
        launcher.write_text(
            "import json, sys\n"
            f"exit_on = {exit_on!r}\n"
            "replies = {\n"
            "    'thread/start': {'thread': {'id': 'thread-1'}, 'sandbox': {'type': 'readOnly'}, 'approvalPolicy': 'never'},\n"
            "    'review/start': {'turn': {'id': 'review-turn'}},\n"
            "}\n"
            "for line in sys.stdin:\n"
            "    request = json.loads(line)\n"
            "    if request['method'] == exit_on:\n"
            "        print('synthetic launcher log', file=sys.stderr, flush=True)\n"
            "        sys.exit(17)\n"
            "    if 'id' in request:\n"
            "        reply = replies.get(request['method'], {})\n"
            "        print(json.dumps({'id': request['id'], 'result': reply}), flush=True)\n",
            encoding="utf-8",
        )
        return self.run_cli(
            directory, "--executable", str(launcher), "--quiet-progress", "--json",
            "--rpc-timeout", "1", "--timeout", "0.3", "--idle-timeout", "0",
        )

    def test_early_exit_reports_exit_code_and_log(self) -> None:
        for method in ("initialize", "thread/read"):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as directory:
                result = self.run_fake_server(Path(directory), exit_on=method)
                self.assertEqual(result.returncode, 1, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["error"], "processExited", result.stderr)
                self.assertEqual(payload["diagnostics"]["exitCode"], 17)
                log = Path(payload["diagnostics"]["logPath"])
                self.assertIn("synthetic launcher log", log.read_text(encoding="utf-8"))
                self.assertIn(str(log), result.stderr)
                self.assertIn("process exited", result.stderr)
                self.assertNotIn("timed out", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_live_process_without_a_result_reports_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_fake_server(Path(directory), exit_on=None)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"], "missingExitedReviewMode")
        self.assertIn("timed out waiting for an exitedReviewMode review", result.stderr)
        self.assertNotIn("process exited", result.stderr)

    def test_missing_launcher_returns_json_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory) / "missing.exe"
            result = self.run_cli(Path(directory), "--json", "--executable", str(launcher))
        self.assertEqual(result.returncode, 1)
        self.assertIsNone(json.loads(result.stdout)["hasBlockingFinding"])
        self.assertIn(f"executable not found: {launcher}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_malformed_protocol_output_does_not_emit_a_reader_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory) / "fake_server.py"
            launcher.write_text(
                "import sys\nsys.stdin.readline()\nprint('null', flush=True)\nsys.exit(17)\n",
                encoding="utf-8",
            )
            result = self.run_cli(Path(directory), "--json", "--executable", str(launcher), "--rpc-timeout", "1")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stdout)["error"], "processExited")
            self.assertNotIn("Traceback", result.stderr)

    def test_invalid_cli_input_returns_json(self) -> None:
        for arguments, message in ((["--target", "baseBranch"], "--branch is required"),
                                   (["--unexpected"], "unrecognized arguments")):
            with self.subTest(arguments=arguments), tempfile.TemporaryDirectory() as directory:
                result = self.run_cli(Path(directory), "--json", *arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(json.loads(result.stdout)["hasBlockingFinding"])
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_help_explains_defaults_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli(Path(directory), "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        help_text = " ".join(result.stdout.split())
        for phrase in ("default: uncommittedChanges", "default: inline", "default: read-only", "Exit codes"):
            self.assertIn(phrase, help_text)


if __name__ == "__main__":
    unittest.main()
