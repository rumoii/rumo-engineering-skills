"""Behavior that both installers must expose through their normal CLI."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from scripts.tests.skill_fixture import CORE_SKILLS, REPO_ROOT, write_skill


def minimal_bin(root: Path, *, python: bool = False) -> Path:
    bin_dir = root / "bin"
    bin_dir.mkdir()
    if os.name == "nt":
        git = shutil.which("git")
        (bin_dir / "git.cmd").write_text(f'@"{git}" %*\n', encoding="utf-8")
    else:
        for command in (
            "awk", "basename", "cat", "dirname", "git", "grep", "head", "ln",
            "mkdir", "mktemp", "readlink", "rm", "sed", "sh", "sleep", "sort", "tr",
        ):
            source = shutil.which(command)
            if source is None:
                raise RuntimeError(f"Missing test fixture command: {command}")
            (bin_dir / command).symlink_to(source)
        if python:
            (bin_dir / "python3").symlink_to(sys.executable)
    return bin_dir


class InstallerUsabilityCases:
    def flag(self, name):
        if os.name != "nt":
            return f"--{name}"
        return "-" + "".join(word.title() for word in name.split("-"))

    def client(self, name):
        return f"{name.title()}Home" if os.name == "nt" else name

    def links(self, name):
        return self.homes[self.client(name)] / "skills"

    def isolated_path(self, bin_dir):
        return {**os.environ, "PATH": str(bin_dir), "HOME": str(self.temp_root),
                "USERPROFILE": str(self.temp_root)}

    def run_ok(self, *args, **kwargs):
        result = self.run_installer(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_link_install_preview_and_uninstall_without_python(self):
        environment = self.isolated_path(minimal_bin(self.temp_root))
        environment.pop("RUMO_SKILL_PROFILES_REPO", None)
        environment["RUMO_FORBIDDEN_TERMS_FILE"] = str(self.temp_root / "missing-terms.txt")
        (self.repo / "draft.json").write_text("{", encoding="utf-8")

        preview = self.run_ok(self.flag("dry-run"), env=environment)
        self.assertFalse(any(home.exists() for home in self.homes.values()))
        installed = self.run_ok(env=environment)
        for client in ("codex", "claude", "agents"):
            summary = f"Skill links in {self.links(client)}: created=2, updated=0, unchanged=0, removed=0"
            self.assertIn(summary, preview)
            self.assertIn(summary, installed)
            self.assertEqual(self.installed(self.client(client)), sorted(CORE_SKILLS))
        next_line = "Next: start a new session in your agent client; the installed skills load automatically."
        self.assertNotIn("RUMO_SKILL_PROFILES_REPO", installed)
        self.assertEqual(installed.splitlines()[-1], next_line)
        self.assertEqual(installed.count("Next:"), 1)

        self.run_ok(self.flag("uninstall"), env=environment)
        self.assertTrue(all(not self.installed(client) for client in self.homes))

    def test_store_stub_is_skipped_and_explicit_python_handles_baseline(self):
        bin_dir = minimal_bin(self.temp_root)
        windows_apps = self.temp_root / "WindowsApps"
        windows_apps.mkdir()
        if os.name == "nt":
            stub = windows_apps / "python.exe"
            shutil.copy2(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", stub)
        else:
            stub = windows_apps / "python"
            stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            stub.chmod(0o755)
        environment = self.isolated_path(windows_apps)
        environment["PATH"] += os.pathsep + str(bin_dir)
        baseline = self.repo / "skills" / "rumo-coding-guidelines"
        write_skill(baseline, "Use when testing the baseline helper.")
        for relative in ("scripts/baseline_block.py", "references/agents-snippet.md"):
            dest = baseline / relative
            dest.parent.mkdir(exist_ok=True)
            shutil.copy2(REPO_ROOT / "skills" / "rumo-coding-guidelines" / relative, dest)
        only_codex = (self.flag("only"), "codex")

        rejected = self.run_installer(*only_codex, self.flag("baseline"), env=environment)
        log = rejected.stdout + rejected.stderr
        self.assertNotEqual(rejected.returncode, 0, log)
        self.assertIn("python3: not found on PATH", log)
        self.assertIn("Microsoft Store stub", log)
        self.assertIn(str(stub), log)
        self.assertIn(f"{self.flag('python')} <path>", log)
        if os.name == "nt":
            self.assertIn("py -3: not found on PATH", log)
        self.assertFalse(any(home.exists() for home in self.homes.values()))

        self.run_ok(*only_codex, env=environment)
        instruction = self.links("codex").parent / "AGENTS.md"
        self.assertFalse(instruction.exists())
        explicit = (self.flag("python"), sys.executable)
        self.run_ok(*only_codex, self.flag("baseline"), *explicit, env=environment)
        self.assertIn("<!-- rumo-engineering-skills:baseline:start -->", instruction.read_text(encoding="utf-8"))

        rejected = self.run_installer(*only_codex, self.flag("uninstall"), env=environment)
        self.assertNotEqual(rejected.returncode, 0, rejected.stdout + rejected.stderr)
        self.assertTrue((self.links("codex") / "rumo-alpha").is_dir())
        self.run_ok(*only_codex, self.flag("uninstall"), *explicit, env=environment)
        self.assertNotIn("<!-- rumo-engineering-skills:baseline:start -->", instruction.read_text(encoding="utf-8"))

    def test_only_is_repeatable_and_applies_to_extras_and_uninstall(self):
        self.run_ok(self.flag("extras"), "rumo-gamma")
        only = (self.flag("only"), "codex, codex", self.flag("only"), "agents")
        preview = self.run_ok(*only, self.flag("remove-extras"), "rumo-gamma", self.flag("dry-run"))
        self.assertNotIn(str(self.links("claude")), preview)
        self.assertTrue((self.links("codex") / "rumo-gamma").is_dir())
        self.run_ok(*only, self.flag("remove-extras"), "rumo-gamma")
        for client in ("codex", "agents"):
            self.assertEqual(self.installed(self.client(client)), sorted(CORE_SKILLS))
        self.assertEqual(self.installed(self.client("claude")), sorted((*CORE_SKILLS, "rumo-gamma")))
        self.run_ok(self.flag("only"), "codex", self.flag("uninstall"))
        self.assertEqual(self.installed(self.client("codex")), [])
        self.assertEqual(self.installed(self.client("agents")), sorted(CORE_SKILLS))

    def test_claude_plugin_skips_linking_and_keeps_previous_links(self):
        self.homes[self.client("claude")] = self.temp_root / "claude team's home"
        claude_home = self.links("claude").parent
        record = claude_home / "plugins" / "installed_plugins.json"
        record.parent.mkdir(parents=True)
        entry = [{"scope": "user", "installPath": str(self.repo), "version": "1.2.0"}]
        plugin_id = "rumo-engineering-skills@rumo-engineering-skills"
        record.write_text(json.dumps({"version": 2, "plugins": {plugin_id: entry}}), encoding="utf-8")
        only_claude = (self.flag("only"), "claude")

        output = self.run_ok(*only_claude, self.flag("extras"), "rumo-gamma")
        self.assertIn(f"Claude Code already has {plugin_id} installed as a plugin", output)
        self.assertFalse(self.links("claude").exists())
        self.assertFalse(self.links("codex").exists())
        hint_prefix = f"Optional: rerun with {self.flag('baseline')} to keep the core rules always on in "
        self.assertNotIn(hint_prefix, output)

        output = self.run_ok(self.flag("only"), "claude,codex")
        codex_instruction = self.links("codex").parent / "AGENTS.md"
        hints = [line for line in output.splitlines() if line.startswith(hint_prefix)]
        self.assertEqual(hints, [f"{hint_prefix}{codex_instruction}; see README."])

        record.write_text(json.dumps({"version": 2, "plugins": {plugin_id: [], "other@market": entry}}), encoding="utf-8")
        self.run_ok(*only_claude)
        record.write_text(json.dumps({"version": 2, "plugins": {plugin_id: entry}}, indent=2), encoding="utf-8")
        output = self.run_ok(*only_claude, self.flag("extras"), "rumo-gamma")
        prefix = "Existing installer links duplicate the plugin. Remove them with: "
        command = next(line[len(prefix):] for line in output.splitlines() if line.startswith(prefix))
        self.assertIn(f"{self.flag('only')} claude {self.flag('uninstall')}", command)
        self.assertEqual(self.installed(self.client("claude")), sorted(CORE_SKILLS))
        shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"]
        result = subprocess.run([*shell, command], cwd=self.repo, capture_output=True, text=True, errors="replace", timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.installed(self.client("claude")), [])
        self.assertTrue(record.is_file())

    def test_matching_links_are_not_recreated(self):
        self.run_ok()
        links = [path for client in self.homes for path in (self.homes[client] / "skills").iterdir()]
        earlier = [(os.readlink(path), path.lstat().st_mtime_ns, path.lstat().st_ino) for path in links]

        output = self.run_ok()
        self.assertEqual(output.count("created=0, updated=0, unchanged=2, removed=0"), len(self.homes))
        self.assertEqual([(os.readlink(path), path.lstat().st_mtime_ns, path.lstat().st_ino) for path in links], earlier)

    def test_partial_failure_reports_completed_and_failed_steps(self):
        blocked_home = self.links("claude").parent
        blocked_home.write_text("keep", encoding="utf-8")

        result = self.run_installer()
        log = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, log)
        self.assertIn("Completed steps:", log)
        self.assertIn(f"Create link: {self.links('codex') / 'rumo-alpha'}", log)
        self.assertIn(f"Failed step: Create skills directory: {self.links('claude')}", log)
        self.assertEqual(blocked_home.read_text(encoding="utf-8"), "keep")
        self.assertEqual(self.installed(self.client("codex")), sorted(CORE_SKILLS))
        self.assertFalse(self.links("agents").exists())

    def test_only_selected_frontmatter_is_checked_before_link_changes(self):
        broken = self.repo / "extras" / "rumo-gamma" / "SKILL.md"
        broken.write_text("---\nname: rumo-wrong\n---\n\nname: rumo-gamma\n", encoding="utf-8")
        only_codex = (self.flag("only"), "codex")
        self.run_ok(*only_codex)

        result = self.run_installer(self.flag("only"), "agents", self.flag("extras"), "rumo-gamma")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Expected frontmatter name 'rumo-gamma'", result.stdout + result.stderr)
        self.assertFalse(self.links("agents").exists())
