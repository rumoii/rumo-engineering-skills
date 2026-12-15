#!/usr/bin/env python3
"""Tests for agent_config.py against the bundled adapters and the fake CLI from test_agent_run; no model is called."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "agent_config.py"

spec = importlib.util.spec_from_file_location("test_agent_run", HERE / "test_agent_run.py")
assert spec and spec.loader
test_agent_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(test_agent_run)
agent_run = test_agent_run.agent_run
BUNDLED = test_agent_run.BUNDLED

spec = importlib.util.spec_from_file_location("agent_config", SCRIPT)
assert spec and spec.loader
agent_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_config)


class AgentConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "配置 目录"
        root.mkdir()
        self.config = root / "agents.json"
        self.runs = root / "runs"
        self.fake = root / "fake_cli.py"
        self.fake.write_text(test_agent_run.FAKE, encoding="utf-8")
        self.log = root / "fake.log"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_config(self, *args: str, cli: str = "codex", mode: str = "ok") -> subprocess.CompletedProcess:
        env = {**os.environ, "RUMO_AGENTS_CONFIG": str(self.config), "FAKE_CLI": cli, "FAKE_MODE": mode,
               "FAKE_DIALECT": test_agent_run.DIALECT[cli], "FAKE_LOG": str(self.log),
               "RUMO_AGENT_ADAPTERS_DIR": str(self.runs / "no-user-adapters")}
        env.pop("RUMO_AGENT_RUNS_DIR", None)
        return subprocess.run([sys.executable, str(SCRIPT), "--runs-dir", str(self.runs), *args],
                              env=env, capture_output=True, timeout=120)

    def test_check_rejects_malformed_stored_lanes_without_a_traceback(self) -> None:
        for lane in ("oops", {}, {"cli": []}, {"cli": "claude", "model": {}}, {"cli": "claude", "effort": []}):
            with self.subTest(lane=lane):
                self.config.write_text(json.dumps({"version": 1, "roles": {"review": [lane]}}), encoding="utf-8")
                before = self.config.read_bytes()
                result = self.run_config("check")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("refused:", result.stderr.decode("utf-8", "replace"))
                self.assertNotIn("Traceback", result.stderr.decode("utf-8", "replace"))
                self.assertEqual(self.config.read_bytes(), before)
                self.assertFalse(self.log.exists())

    def test_missing_configuration_tells_the_user_to_run_setup(self) -> None:
        for args in (("show",), ("lanes", "review"), ("check",)):
            with self.subTest(args=args):
                result = self.run_config(*args)
                self.assertEqual(result.returncode, 3)
                self.assertIn("rumo-setup", result.stderr.decode("utf-8", "replace"))

    def test_set_role_keeps_other_roles_and_settings_byte_identical(self) -> None:
        self.assertEqual(self.run_config("set-role", "review", "--lane", "codex:gpt-6.1-sol@high", "--lane", "claude@max").returncode, 0)
        self.assertEqual(self.run_config("set-auto-panel", "allow").returncode, 0)
        self.assertEqual(self.run_config("set-role", "delegate", "--lane", "codex@medium").returncode, 0)
        before = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(self.run_config("set-role", "delegate", "--lane", "claude:opus@high").returncode, 0)
        after = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(after["roles"]["review"], before["roles"]["review"])
        self.assertEqual(after["auto_panel"], "allow")
        self.assertEqual(after["roles"]["delegate"], [{"cli": "claude", "model": "opus", "effort": "high"}])
        lanes = json.loads(self.run_config("lanes", "review").stdout)
        self.assertEqual([lane["label"] for lane in lanes["lanes"]], ["codex:gpt-6.1-sol@high", "claude@max"])
        self.assertEqual(lanes["auto_panel"], "allow")

    def test_invalid_lanes_are_refused_and_nothing_is_written(self) -> None:
        for lane in ("qwen@high", "claude@ultra", "nosuchcli", "gemini", "codex:@high", "Codex"):
            with self.subTest(lane=lane):
                result = self.run_config("set-role", "review", "--lane", lane)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(self.config.exists())
        self.assertEqual(self.run_config("set-role", "delegate", "--lane", "codex", "--lane", "claude").returncode, 2)
        self.assertEqual(self.run_config("set-role", "review", "--lane", "codex", "--executable", "claude=/x").returncode, 2)
        self.assertFalse(self.config.exists())

    def test_delegate_lanes_are_told_apart_by_use(self) -> None:
        result = self.run_config("set-role", "delegate", "--lane", "测试=claude:sonnet@medium", "--lane", "实现=codex@high")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        lanes = json.loads(self.run_config("lanes", "delegate").stdout)["lanes"]
        self.assertEqual([(lane["use"], lane["label"]) for lane in lanes],
                         [("测试", "测试=claude:sonnet@medium"), ("实现", "实现=codex@high")])
        for args in (("delegate", "--lane", "测试=claude", "--lane", "测试=codex"),
                     ("delegate", "--lane", "测试=claude", "--lane", "codex"),
                     ("review", "--lane", "测试=claude"),
                     ("delegate", "--lane", "=claude")):
            with self.subTest(args=args):
                self.assertEqual(self.run_config("set-role", *args).returncode, 2)
        self.assertEqual(json.loads(self.run_config("lanes", "delegate").stdout)["lanes"], lanes)

    def test_model_executables_are_saved_and_shown_per_lane(self) -> None:
        models = ("company-codex/gpt-6.1-sol", "xiaomi-token-plan-cn/mimo-v2.6-pro", "ollama/qwen:uncensored-4b")
        paths = [str(self.fake.with_name(f"launcher={index}.py")) for index in range(len(models))]
        args = ["set-role", "review"]
        for model, path in zip(models, paths):
            args += ["--lane", f"pi:{model}@high", "--executable", f"pi:{model}={path}"]
        result = self.run_config(*args)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        shown = self.run_config("show")
        self.assertEqual(shown.returncode, 0, shown.stderr.decode("utf-8", "replace"))
        lanes = json.loads(shown.stdout)["roles"]["review"]
        self.assertEqual(lanes, [{"cli": "pi", "model": model, "effort": "high", "executable": path}
                                 for model, path in zip(models, paths)])
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["version"], 1)

    def test_model_executable_takes_priority_in_either_argument_order(self) -> None:
        for pairs in (("pi:model=/specific", "pi=/fallback"), ("pi=/fallback", "pi:model=/specific")):
            with self.subTest(pairs=pairs):
                result = self.run_config("set-role", "review", "--lane", "pi:model@high", "--lane", "pi:model@low",
                                         "--lane", "pi:other@high", "--lane", "pi",
                                         "--executable", pairs[0], "--executable", pairs[1])
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                lanes = json.loads(self.run_config("show").stdout)["roles"]["review"]
                self.assertEqual([lane["executable"] for lane in lanes],
                                 ["/specific", "/specific", "/fallback", "/fallback"])

    def test_unmatched_executable_names_the_value_and_keeps_the_configuration(self) -> None:
        self.assertEqual(self.run_config("set-role", "review", "--lane", "pi:model@high").returncode, 0)
        before = self.config.read_bytes()
        for pair in ("pi:models=/wrong", "pi:Model=/wrong", "codex:model=/wrong", "claude=/wrong"):
            for command in (("set-role", "review"), ("check",)):
                with self.subTest(pair=pair, command=command):
                    result = self.run_config(*command, "--lane", "pi:model@high", "--executable", pair)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(pair, result.stderr.decode("utf-8", "replace"))
                    self.assertEqual(self.config.read_bytes(), before)

    def test_cli_executable_still_applies_to_every_lane_of_that_cli(self) -> None:
        result = self.run_config("set-role", "review", "--lane", "pi:one@high", "--lane", "pi:two@low",
                                 "--lane", "pi", "--lane", "codex", "--executable", "pi=/shared")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        lanes = json.loads(self.run_config("show").stdout)["roles"]["review"]
        self.assertEqual([lane.get("executable") for lane in lanes], ["/shared", "/shared", "/shared", None])

    def test_repeated_executable_selectors_keep_the_last_path(self) -> None:
        for selector in ("pi", "pi:model"):
            with self.subTest(selector=selector):
                result = self.run_config("set-role", "review", "--lane", "pi:model@high",
                                         "--executable", f"{selector}=/first", "--executable", f"{selector}=/last")
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                lane = json.loads(self.run_config("show").stdout)["roles"]["review"][0]
                self.assertEqual(lane["executable"], "/last")

    def test_check_uses_model_executables_for_candidate_and_stored_lanes(self) -> None:
        other = self.fake.with_name("other_cli.py")
        other.write_text(test_agent_run.FAKE.replace("fake 9.9.9", "fake 8.8.8"), encoding="utf-8")
        lane_args = ["--lane", "pi:one@high", "--lane", "pi:two@high"]
        pairs = ["--executable", f"pi:one={self.fake}", "--executable", f"pi:two={other}"]
        self.assertEqual(self.run_config("set-role", "review", *lane_args).returncode, 0)
        before = self.config.read_bytes()
        for candidates in (lane_args, []):
            with self.subTest(candidates=candidates):
                result = self.run_config("check", *candidates, *pairs, cli="pi")
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace") + result.stdout.decode())
                self.assertEqual([row["version"] for row in json.loads(result.stdout)["lanes"]],
                                 ["fake 9.9.9", "fake 8.8.8"])
                self.assertEqual(self.config.read_bytes(), before)

    def test_a_stale_lane_never_blocks_repairing_the_configuration(self) -> None:
        # An adapter update can drop an effort that a saved lane still names.
        stale = {"version": 1, "auto_panel": "ask", "roles": {"review": [{"cli": "claude", "effort": "gone"}]}}
        self.config.write_text(json.dumps(stale), encoding="utf-8")
        self.assertEqual(self.run_config("set-auto-panel", "off").returncode, 0)
        self.assertEqual(self.run_config("set-role", "delegate", "--lane", "claude@high").returncode, 0)
        check = self.run_config("check")
        self.assertEqual(check.returncode, 2)
        rows = {row["lane"]: row["problems"] for row in json.loads(check.stdout)["lanes"]}
        self.assertTrue(rows["claude@gone"])
        self.assertEqual(self.run_config("set-role", "review", "--lane", "claude@high").returncode, 0)
        self.assertEqual(self.run_config("show").returncode, 0)
        saved = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(saved["auto_panel"], "off")

    def test_lanes_skip_bad_entries_and_keep_a_runnable_review_lane(self) -> None:
        config = {"version": 1, "auto_panel": "allow", "roles": {
            "review": [{"cli": "claude", "effort": "retired"}, "broken",
                       {"cli": "codex", "effort": "high", "executable": str(self.fake)}],
            "delegate": [{"cli": "no-adapter"}],
        }}
        self.config.write_text(json.dumps(config), encoding="utf-8")
        before = self.config.read_bytes()
        result = self.run_config("lanes", "review")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        report = json.loads(result.stdout)
        self.assertEqual((report["role"], report["available"], report["auto_panel"]), ("review", True, "allow"))
        self.assertEqual([lane["label"] for lane in report["lanes"]], ["codex@high"])
        self.assertEqual([lane["index"] for lane in report["skipped"]], [1, 2])
        self.assertIn("does not offer effort 'retired'", report["skipped"][0]["problems"][0])
        self.assertEqual(report["skipped"][1]["problems"], ["each lane must be an object with a cli"])

        # Use the same fields the panel passes to agent_run, with a fake executable.
        lane = report["lanes"][0]
        run = subprocess.run(
            [sys.executable, str(agent_config.RUNNER), "start", lane["cli"], "--cwd", str(self.config.parent),
             "--prompt-file", str(self.config), "--access", "read-only", "--effort", lane["effort"],
             "--executable", lane["executable"], "--runs-dir", str(self.runs), "--no-window"],
            env={**os.environ, "FAKE_CLI": "codex", "FAKE_MODE": "ok", "FAKE_DIALECT": "codex",
                 "FAKE_LOG": str(self.log), "RUMO_AGENT_ADAPTERS_DIR": str(self.runs / "no-user-adapters")},
            capture_output=True, timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(run.stdout)["effort"], "high")
        self.assertEqual(self.config.read_bytes(), before)

    def test_unavailable_review_still_reports_auto_panel(self) -> None:
        for lanes in ([], [{"cli": "no-adapter"}]):
            with self.subTest(lanes=lanes):
                self.config.write_text(json.dumps({"version": 1, "auto_panel": "off", "roles": {
                    "review": lanes, "delegate": [{"cli": "codex"}],
                }}), encoding="utf-8")
                result = self.run_config("lanes", "review")
                self.assertEqual(result.returncode, 3, result.stderr.decode("utf-8", "replace"))
                self.assertTrue(result.stdout, "exit 3 did not include the panel setting")
                report = json.loads(result.stdout)
                self.assertEqual((report["available"], report["lanes"], report["auto_panel"]), (False, [], "off"))
                self.assertEqual(len(report["skipped"]), len(lanes))
                if lanes:
                    self.assertEqual(report["skipped"][0]["problems"], ["no adapter named 'no-adapter'"])

    def test_lanes_skip_ambiguous_delegate_labels_only(self) -> None:
        lanes = [{"cli": "codex", "use": "tests"}, {"cli": "claude", "use": "tests"},
                 {"cli": "pi", "use": "implementation"}, {"cli": "qwen", "use": []}]
        self.config.write_text(json.dumps({"version": 1, "roles": {"delegate": lanes}}), encoding="utf-8")
        result = self.run_config("lanes", "delegate")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        report = json.loads(result.stdout)
        self.assertEqual([lane["use"] for lane in report["lanes"]], ["implementation"])
        self.assertEqual([lane["index"] for lane in report["skipped"]], [1, 2, 4])
        self.assertIn("distinct use label", report["skipped"][0]["problems"][0])

    def test_lanes_reject_a_broken_file_structure(self) -> None:
        self.config.write_text('{"version": 1, "roles": {"review": [], "delegate": false}}', encoding="utf-8")
        result = self.run_config("lanes", "review")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertIn(b"delegate must be a list of lanes", result.stderr)

    def test_the_retired_design_role_is_dropped_on_the_next_write(self) -> None:
        old = {"version": 1, "auto_panel": "ask", "roles": {"design": [{"cli": "codex"}], "review": [{"cli": "codex"}]}}
        self.config.write_text(json.dumps(old), encoding="utf-8")
        shown = json.loads(self.run_config("show").stdout)
        self.assertNotIn("design", shown["roles"])
        self.assertEqual(self.run_config("set-auto-panel", "off").returncode, 0)
        saved = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(saved["roles"], {"review": [{"cli": "codex"}]})
        self.assertEqual(self.run_config("set-role", "design", "--lane", "codex").returncode, 2)

    def test_check_without_lanes_reports_not_configured(self) -> None:
        self.assertEqual(self.run_config("set-auto-panel", "allow").returncode, 0)
        self.assertEqual(self.run_config("check").returncode, 3)

    def test_non_string_use_labels_are_refused_not_crashed(self) -> None:
        bad = {"version": 1, "roles": {"delegate": [{"cli": "codex", "use": {"x": 1}}, {"cli": "codex", "use": {"y": 2}}]}}
        self.config.write_text(json.dumps(bad), encoding="utf-8")
        result = self.run_config("show")
        self.assertEqual(result.returncode, 2)
        self.assertIn("use must be a nonempty string", result.stderr.decode("utf-8", "replace"))

    def test_a_corrupt_or_unknown_configuration_fails_closed(self) -> None:
        for content in ("{", json.dumps({"version": 2, "roles": {}}),
                        json.dumps({"version": 1, "roles": {"swarm": []}}),
                        json.dumps({"version": 1, "auto_panel": "always", "roles": {}})):
            with self.subTest(content=content):
                self.config.write_text(content, encoding="utf-8")
                self.assertEqual(self.run_config("show").returncode, 2)
                self.assertEqual(self.run_config("set-auto-panel", "off").returncode, 2)
                self.assertEqual(self.config.read_text(encoding="utf-8"), content)

    def test_a_newer_configuration_asks_for_an_update(self) -> None:
        content = json.dumps({"version": 2, "roles": {}})
        self.config.write_text(content, encoding="utf-8")
        result = self.run_config("set-auto-panel", "off")
        self.assertEqual(result.returncode, 2)
        self.assertIn("written by a newer rumo-engineering-skills", result.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.config.read_text(encoding="utf-8"), content)

    def test_probe_runs_one_read_only_turn_per_distinct_lane(self) -> None:
        exe = f"codex={self.fake}"
        self.assertEqual(self.run_config("set-role", "review", "--lane", "codex@high", "--executable", exe).returncode, 0)
        self.assertEqual(self.run_config("set-role", "delegate", "--lane", "codex@high", "--executable", exe).returncode, 0)
        result = self.run_config("check", "--probe")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace") + result.stdout.decode())
        report = json.loads(result.stdout)
        self.assertEqual(len(report["lanes"]), 1)
        self.assertEqual(report["lanes"][0]["roles"], ["review", "delegate"])
        self.assertTrue(report["lanes"][0]["probe"]["ok"])
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertIn("read-only", calls[0]["argv"])
        self.assertIn('model_reasoning_effort="high"', calls[0]["argv"])

    def test_a_failed_probe_is_reported(self) -> None:
        result = self.run_config("check", "--probe", "--lane", "codex@low", "--executable", f"codex={self.fake}", mode="fail")
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)
        self.assertFalse(report["lanes"][0]["probe"]["ok"])
        self.assertIn("probe failed", report["lanes"][0]["problems"])

    def test_model_listing_subprocess_omits_the_starling_token(self) -> None:
        self.fake.write_text(
            'import json, os\n'
            'slug = "unexpected-token" if "STARLING_TOOL_TOKEN" in os.environ else os.environ["FAKE_SETTING"]\n'
            'print(json.dumps({"models": [{"slug": slug}]}))\n',
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"STARLING_TOOL_TOKEN": "parent-fixture", "FAKE_SETTING": "fixture-model"}):
            result = self.run_config("models", "codex", "--executable", str(self.fake))
            self.assertEqual(os.environ["STARLING_TOOL_TOKEN"], "parent-fixture")
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(result.stdout)["models"], [{"id": "fixture-model", "efforts": []}])

    def test_subcommand_help_explains_purpose_and_exit_codes(self) -> None:
        for command, purpose in (
            ("show", "configuration"), ("lanes", "auto_panel"), ("models", "models a CLI offers"),
            ("check", "candidate"), ("set-role", "role's lanes"), ("set-auto-panel", "multi-model"),
        ):
            with self.subTest(command=command):
                result = self.run_config(command, "--help")
                self.assertEqual(result.returncode, 0)
                out = result.stdout.decode("utf-8")
                self.assertIn(purpose, out)
                self.assertIn("Exit codes", out)
        out = self.run_config("check", "--help").stdout.decode("utf-8")
        self.assertIn("300 seconds", out)


class ModelListingTest(unittest.TestCase):
    """Listing samples are constructed from the shapes codex, grok, and pi printed on 2026-10-23."""

    def listed(self, cli: str, stdout: str) -> list[dict]:
        result = subprocess.CompletedProcess([], 0, stdout.encode("utf-8"), b"")
        with patch.object(agent_config.subprocess, "run", return_value=result):
            return agent_config.list_models(BUNDLED[cli], ["fake"])["models"]

    def test_codex_catalog_keeps_visible_models_with_their_efforts(self) -> None:
        catalog = {"models": [
            {"slug": "gpt-6.1-sol", "visibility": "list", "default_reasoning_level": "low",
             "supported_reasoning_levels": [{"effort": "low"}, {"effort": "ultra"}]},
            {"slug": "codex-auto-review", "visibility": "hide", "supported_reasoning_levels": []},
            {"slug": "gpt-5.5", "visibility": "list", "supported_reasoning_levels": [{"effort": "high"}]},
        ]}
        self.assertEqual(self.listed("codex", json.dumps(catalog)), [
            {"id": "gpt-6.1-sol", "efforts": ["low", "ultra"], "default_effort": "low"},
            {"id": "gpt-5.5", "efforts": ["high"]},
        ])

    def test_text_listings_become_model_ids(self) -> None:
        grok = "You are logged in.\n\nDefault model: grok-4.7\n\nAvailable models:\n  * grok-4.7 (default)\n  - grok-4.7-build-fast\n  - grok-4.6\n"
        self.assertEqual([m["id"] for m in self.listed("grok", grok)], ["grok-4.7", "grok-4.7-build-fast", "grok-4.6"])
        pi = ("provider              model               context  max-out  thinking  images\n"
              "ollama                qwen:uncensored-4b  32.8K    512      no        no    \n"
              "deepseek              deepseek-v4-pro     1.0M     64K      yes       no    \n")
        self.assertEqual([m["id"] for m in self.listed("pi", pi)], ["ollama/qwen:uncensored-4b", "deepseek/deepseek-v4-pro"])

    def test_fixed_aliases_and_unlistable_clis_need_no_command(self) -> None:
        with patch.object(agent_config.subprocess, "run") as run:
            self.assertEqual([m["id"] for m in agent_config.list_models(BUNDLED["claude"], None)["models"]], ["fable", "opus", "sonnet"])
            self.assertEqual(agent_config.list_models(BUNDLED["qwen"], None)["models"], [])
            run.assert_not_called()

    def test_a_failed_listing_is_refused(self) -> None:
        result = subprocess.CompletedProcess([], 1, b"", b"not signed in")
        with patch.object(agent_config.subprocess, "run", return_value=result), self.assertRaises(agent_config.Refused):
            agent_config.list_models(BUNDLED["grok"], ["fake"])

    def test_malformed_models_entries_make_the_adapter_invalid(self) -> None:
        base = {**BUNDLED["claude"]}
        for models in ({"static": []}, {"args": ["models"], "format": "yaml"},
                       {"args": ["{cwd}"], "format": "json", "items": "m", "id": "id"},
                       {"args": ["ls"], "format": "text", "pattern": r"(?P<x>\S+)", "id": "{id}"},
                       {"args": ["--dangerously-skip-permissions"], "format": "text", "pattern": "(?P<id>.+)"}):
            with self.subTest(models=models):
                self.assertTrue(agent_run.validate_adapter({**base, "models": models}))
        for name, adapter in BUNDLED.items():
            with self.subTest(cli=name):
                self.assertEqual(agent_run.validate_adapter(adapter), [])


if __name__ == "__main__":
    unittest.main()
