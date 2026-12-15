from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from scripts.tests.skill_fixture import CORE_SKILLS, build_fixture_repo, promote_extra
from scripts.tests.installer_usability import InstallerUsabilityCases, minimal_bin


REPO_ROOT = Path(__file__).resolve().parents[2]
SH = shutil.which("sh")
BASELINE_START = "<!-- rumo-engineering-skills:baseline:start -->"


class InstallShellModeTests(unittest.TestCase):
    def test_installer_is_executable_in_git(self) -> None:
        entry = subprocess.check_output(
            ["git", "ls-files", "-s", "install.sh"], cwd=REPO_ROOT, text=True
        )
        self.assertTrue(entry.startswith("100755 "), entry)


@unittest.skipUnless(SH and os.name != "nt", "POSIX sh is not available on this host")
class InstallShellTests(unittest.TestCase):
    def run_installer(
        self,
        temp_root: Path,
        codex_home: Path,
        claude_home: Path,
        agents_home: Path,
        *extra: str,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                SH,
                str(REPO_ROOT / "install.sh"),
                "--repo",
                str(REPO_ROOT),
                "--codex-home",
                str(codex_home),
                "--claude-home",
                str(claude_home),
                "--agents-home",
                str(agents_home),
                "--no-pull",
                *extra,
            ],
            cwd=REPO_ROOT,
            env={**os.environ, "HOME": str(temp_root)},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_links_rumo_skills_for_codex_claude_and_grok(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            claude_home = temp_root / "claude"
            agents_home = temp_root / "agents"

            for home in (claude_home, agents_home):
                preserved = home / "skills" / "third-party-skill"
                preserved.mkdir(parents=True)
                (preserved / "SKILL.md").write_text(
                    "# Third Party\n", encoding="utf-8"
                )

            result = self.run_installer(
                temp_root, codex_home, claude_home, agents_home
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            repo_skills = sorted(
                path.name for path in (REPO_ROOT / "skills").iterdir() if path.is_dir()
            )
            rumo_skills = [name for name in repo_skills if name.startswith("rumo-")]

            self.assert_link_targets(codex_home / "skills", repo_skills)
            self.assert_link_targets(claude_home / "skills", rumo_skills)
            self.assert_link_targets(agents_home / "skills", rumo_skills)
            self.assertTrue((claude_home / "skills" / "third-party-skill").is_dir())
            self.assertTrue((agents_home / "skills" / "third-party-skill").is_dir())

    def test_foreign_link_stops_all_clients_before_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            claude_home = temp_root / "claude"
            agents_home = temp_root / "agents"
            foreign = temp_root / "personal-skills" / "rumo-git-commit"
            foreign.mkdir(parents=True)
            conflict = claude_home / "skills" / "rumo-git-commit"
            conflict.parent.mkdir(parents=True)
            conflict.symlink_to(foreign, target_is_directory=True)

            result = self.run_installer(
                temp_root, codex_home, claude_home, agents_home
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Skill link preflight failed", result.stderr)
            self.assertEqual(conflict.resolve(), foreign.resolve())
            self.assertFalse(
                (codex_home / "skills" / "rumo-coding-guidelines").exists()
            )

    def test_explicit_flag_replaces_foreign_link(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            claude_home = temp_root / "claude"
            agents_home = temp_root / "agents"
            foreign = temp_root / "personal-skills" / "rumo-git-commit"
            foreign.mkdir(parents=True)
            conflict = codex_home / "skills" / "rumo-git-commit"
            conflict.parent.mkdir(parents=True)
            conflict.symlink_to(foreign, target_is_directory=True)

            result = self.run_installer(
                temp_root,
                codex_home,
                claude_home,
                agents_home,
                "--replace-foreign-links",
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(
                conflict.resolve(), (REPO_ROOT / "skills" / "rumo-git-commit").resolve()
            )

    def test_real_directory_is_never_replaced(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            claude_home = temp_root / "claude"
            agents_home = temp_root / "agents"
            conflict = codex_home / "skills" / "rumo-git-commit"
            conflict.mkdir(parents=True)
            marker = conflict / "keep.txt"
            marker.write_text("keep\n", encoding="utf-8")

            result = self.run_installer(
                temp_root,
                codex_home,
                claude_home,
                agents_home,
                "--replace-foreign-links",
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("real file or directory", result.stderr)
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep\n")
            self.assertFalse(
                (claude_home / "skills" / "rumo-coding-guidelines").exists()
            )

    def test_skips_absent_optional_clients(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            bin_dir = self.minimal_bin(temp_root)

            result = subprocess.run(
                [
                    SH,
                    str(REPO_ROOT / "install.sh"),
                    "--repo",
                    str(REPO_ROOT),
                    "--codex-home",
                    str(codex_home),
                    "--no-pull",
                ],
                cwd=REPO_ROOT,
                env={"HOME": str(temp_root), "PATH": str(bin_dir)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((codex_home / "skills").is_dir())
            self.assertFalse((temp_root / ".claude").exists())
            self.assertFalse((temp_root / ".agents").exists())
            self.assertIn("Claude Code was not detected; skipping.", result.stdout)
            self.assertIn(
                "A shared agent client was not detected; skipping.", result.stdout
            )

            explicit_claude = temp_root / "explicit-claude"
            explicit_agents = temp_root / "explicit-agents"
            forced_result = subprocess.run(
                [
                    SH,
                    str(REPO_ROOT / "install.sh"),
                    "--repo",
                    str(REPO_ROOT),
                    "--codex-home",
                    str(codex_home),
                    "--claude-home",
                    str(explicit_claude),
                    "--agents-home",
                    str(explicit_agents),
                    "--no-pull",
                ],
                cwd=REPO_ROOT,
                env={"HOME": str(temp_root), "PATH": str(bin_dir)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                forced_result.returncode,
                0,
                forced_result.stdout + forced_result.stderr,
            )
            self.assert_link_targets(
                explicit_claude / "skills",
                [
                    path.name
                    for path in (REPO_ROOT / "skills").iterdir()
                    if path.is_dir() and path.name.startswith("rumo-")
                ],
            )
            self.assert_link_targets(
                explicit_agents / "skills",
                [
                    path.name
                    for path in (REPO_ROOT / "skills").iterdir()
                    if path.is_dir() and path.name.startswith("rumo-")
                ],
            )

    def minimal_bin(self, temp_root: Path) -> Path:
        """Expose only the tools the installer needs, hiding installed clients."""
        return minimal_bin(temp_root, python=True)

    def test_skips_undetected_codex(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            claude_home = temp_root / "claude"
            bin_dir = self.minimal_bin(temp_root)

            result = subprocess.run(
                [
                    SH,
                    str(REPO_ROOT / "install.sh"),
                    "--repo",
                    str(REPO_ROOT),
                    "--claude-home",
                    str(claude_home),
                    "--no-pull",
                ],
                cwd=REPO_ROOT,
                env={"HOME": str(temp_root), "PATH": str(bin_dir)},
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Codex was not detected; skipping.", result.stdout)
            self.assertFalse((temp_root / ".codex").exists())
            self.assert_link_targets(claude_home / "skills", ["rumo-git-commit"])

    def test_claude_home_precedence_and_dry_run(self) -> None:
        for selection in ("native", "legacy", "explicit", "default"):
            with self.subTest(selection=selection), tempfile.TemporaryDirectory() as temp_dir:
                temp_root = Path(temp_dir)
                bin_dir = self.minimal_bin(temp_root)
                environment = {"HOME": str(temp_root), "PATH": str(bin_dir)}
                native, legacy, explicit = (temp_root / name for name in ("native", "legacy", "explicit"))
                if selection != "default":
                    environment["CLAUDE_CONFIG_DIR"] = str(native)
                if selection in ("legacy", "explicit"):
                    environment["CLAUDE_HOME"] = str(legacy)
                extra = ["--claude-home", str(explicit)] if selection == "explicit" else []
                expected = {"native": native, "legacy": legacy, "explicit": explicit, "default": temp_root / ".claude"}[selection]
                if selection == "default":
                    expected.mkdir()

                result = subprocess.run(
                    [SH, str(REPO_ROOT / "install.sh"), "--repo", str(REPO_ROOT), "--no-pull", "--dry-run", *extra],
                    cwd=REPO_ROOT, env=environment, capture_output=True, text=True, check=False,
                )

                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(str(expected / "skills"), result.stdout)
                for home in (native, legacy, explicit, temp_root / ".claude"):
                    self.assertFalse((home / "skills").exists(), home)
                self.assertFalse((temp_root / ".codex").exists())
                self.assertFalse((temp_root / ".agents").exists())

    def test_native_claude_home_install_baseline_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            target = temp_root / "native-claude"
            environment = {
                "HOME": str(temp_root),
                "PATH": str(self.minimal_bin(temp_root)),
                "CLAUDE_CONFIG_DIR": str(target),
            }
            command = [SH, str(REPO_ROOT / "install.sh"), "--repo", str(REPO_ROOT), "--no-pull"]

            result = subprocess.run([*command, "--baseline"], cwd=REPO_ROOT, env=environment, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assert_link_targets(target / "skills", ["rumo-git-commit"])
            self.assertIn(BASELINE_START, (target / "CLAUDE.md").read_text(encoding="utf-8"))

            result = subprocess.run([*command, "--uninstall"], cwd=REPO_ROOT, env=environment, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(any((target / "skills").iterdir()))
            self.assertNotIn(BASELINE_START, (target / "CLAUDE.md").read_text(encoding="utf-8"))
            for client_home in (".claude", ".codex", ".agents"):
                self.assertFalse((temp_root / client_home).exists(), client_home)

    def test_existing_shared_agents_home_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / ".agents").mkdir()
            bin_dir = self.minimal_bin(temp_root)

            result = subprocess.run(
                [SH, str(REPO_ROOT / "install.sh"), "--repo", str(REPO_ROOT), "--no-pull"],
                cwd=REPO_ROOT,
                env={"HOME": str(temp_root), "PATH": str(bin_dir)},
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assert_link_targets(temp_root / ".agents" / "skills", ["rumo-git-commit"])
            self.assertFalse((temp_root / ".codex").exists())
            self.assertFalse((temp_root / ".claude").exists())

    def test_no_detected_client_stops_without_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            bin_dir = self.minimal_bin(temp_root)

            result = subprocess.run(
                [SH, str(REPO_ROOT / "install.sh"), "--repo", str(REPO_ROOT), "--no-pull"],
                cwd=REPO_ROOT,
                env={"HOME": str(temp_root), "PATH": str(bin_dir)},
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No supported agent client was detected", result.stderr)
            self.assertEqual(sorted(path.name for path in temp_root.iterdir()), ["bin"])

    def test_profiles_repo_option_persists_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            profiles_repo = temp_root / "private-profiles"
            (profiles_repo / "profiles").mkdir(parents=True)

            arguments = (
                temp_root,
                temp_root / "codex",
                temp_root / "claude",
                temp_root / "agents",
                "--profiles-repo",
                str(profiles_repo),
            )
            result = self.run_installer(*arguments)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            config_path = temp_root / ".rumo-engineering-skills" / "config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(Path(config["profiles_repo"]), profiles_repo.resolve())
            modified = config_path.stat().st_mtime_ns
            result = self.run_installer(*arguments)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(config_path.stat().st_mtime_ns, modified)

    def test_profiles_repo_dry_run_does_not_persist_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            profiles_repo = temp_root / "private-profiles"
            (profiles_repo / "profiles").mkdir(parents=True)

            result = self.run_installer(
                temp_root,
                temp_root / "codex",
                temp_root / "claude",
                temp_root / "agents",
                "--profiles-repo",
                str(profiles_repo),
                "--dry-run",
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(
                (temp_root / ".rumo-engineering-skills" / "config.json").exists()
            )

    def test_invalid_profiles_repo_stops_before_link_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            invalid = temp_root / "missing-profiles"
            invalid.mkdir()
            codex_home = temp_root / "codex"

            result = self.run_installer(
                temp_root,
                codex_home,
                temp_root / "claude",
                temp_root / "agents",
                "--profiles-repo",
                str(invalid),
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must contain a profiles directory", result.stderr)
            self.assertFalse((codex_home / "skills").exists())

    def test_baseline_flags_add_keep_and_remove_the_block(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            codex_home = temp_root / "codex"
            claude_home = temp_root / "claude"
            claude_md = claude_home / "CLAUDE.md"
            codex_md = codex_home / "AGENTS.md"
            claude_home.mkdir()
            claude_md.write_bytes(b"# mine\r\n")

            def install(*extra: str) -> subprocess.CompletedProcess[str]:
                return self.run_installer(
                    temp_root, codex_home, claude_home, temp_root / "agents", *extra
                )

            result = install()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("rerun with --baseline", result.stdout)
            self.assertEqual(claude_md.read_bytes(), b"# mine\r\n")
            self.assertFalse(codex_md.exists())

            result = install("--baseline", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("Would update baseline (added)", result.stdout)
            self.assertEqual(claude_md.read_bytes(), b"# mine\r\n")
            self.assertFalse(codex_md.exists())

            result = install("--baseline")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            installed = claude_md.read_bytes()
            self.assertTrue(installed.startswith(b"# mine\r\n\r\n" + BASELINE_START.encode()))
            self.assertIn(BASELINE_START, codex_md.read_text(encoding="utf-8"))

            result = install()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("rerun with --baseline", result.stdout)
            self.assertEqual(claude_md.read_bytes(), installed)

            result = install("--baseline", "--remove-baseline")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(claude_md.read_bytes(), installed)

            result = install("--remove-baseline")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(claude_md.read_bytes(), b"# mine\r\n")
            self.assertNotIn(BASELINE_START, codex_md.read_text(encoding="utf-8"))

            self.assertEqual(install("--baseline").returncode, 0)
            result = install("--uninstall")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(claude_md.read_bytes(), b"# mine\r\n")
            self.assertNotIn(BASELINE_START, codex_md.read_text(encoding="utf-8"))
            self.assertFalse(any((claude_home / "skills").iterdir()))

    def assert_link_targets(self, skills_dir: Path, expected_names: list[str]) -> None:
        for name in expected_names:
            link = skills_dir / name
            self.assertTrue(link.is_symlink(), link)
            self.assertEqual(link.resolve(), (REPO_ROOT / "skills" / name).resolve())


@unittest.skipUnless(SH and os.name != "nt", "POSIX sh is not available on this host")
class InstallShellExtrasTests(InstallerUsabilityCases, unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_root = Path(self.temp_dir.name)
        self.repo = build_fixture_repo(self.temp_root)
        # Name every client home so detection never reaches the real user profile.
        self.homes = {
            "codex": self.temp_root / "codex",
            "claude": self.temp_root / "claude",
            "agents": self.temp_root / "agents",
        }

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def run_installer(
        self, *extra: str, pull: bool = False, env: dict[str, str] | None = None, timeout: int = 30
    ) -> subprocess.CompletedProcess[str]:
        command = [SH, str(self.repo / "install.sh"), "--repo", str(self.repo)]
        if not pull:
            command.append("--no-pull")
        for client, home in self.homes.items():
            command.extend((f"--{client}-home", str(home)))
        command.extend(extra)
        return subprocess.run(
            command,
            cwd=self.repo,
            env=env or {**os.environ, "HOME": str(self.temp_root)},
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )

    def create_link(self, link: Path, target: Path) -> None:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)

    def installed(self, client: str) -> list[str]:
        skills = self.homes[client] / "skills"
        return sorted(path.name for path in skills.iterdir()) if skills.is_dir() else []

    def assert_links_to(self, client: str, name: str, root: str) -> None:
        link = self.homes[client] / "skills" / name
        self.assertEqual(link.resolve(), (self.repo / root / name).resolve(), name)

    def test_default_install_links_only_default_skills(self) -> None:
        result = self.run_installer()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for client in self.homes:
            self.assertEqual(self.installed(client), sorted(CORE_SKILLS))

    def test_list_extras_changes_nothing(self) -> None:
        result = self.run_installer("--list-extras")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("rumo-gamma  Use when testing optional skill rumo-gamma.", result.stdout)
        self.assertIn("rumo-delta", result.stdout)
        for home in self.homes.values():
            self.assertFalse(home.exists())

    def test_extras_are_installed_preserved_and_removed(self) -> None:
        result = self.run_installer("--extras", "rumo-gamma,rumo-delta")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assert_links_to("codex", "rumo-gamma", "extras")
        self.assert_links_to("claude", "rumo-delta", "extras")

        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            self.installed("claude"), sorted((*CORE_SKILLS, "rumo-delta", "rumo-gamma"))
        )

        result = self.run_installer("--remove-extras", "rumo-gamma")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Removed optional skill rumo-gamma.", result.stdout)
        self.assertEqual(self.installed("codex"), sorted((*CORE_SKILLS, "rumo-delta")))

    def test_unknown_extra_fails_before_any_change(self) -> None:
        for name in (
            "rumo-missing",
            "rumo-gamma/../../skills/rumo-alpha",
            "rumo-delta rumo-gamma",
            "rumo-delta\trumo-gamma",
        ):
            result = self.run_installer("--extras", name)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unknown optional skill", result.stderr)
            for home in self.homes.values():
                self.assertFalse(home.exists())

    def test_same_name_in_extras_and_remove_extras_fails(self) -> None:
        result = self.run_installer(
            "--extras", "rumo-gamma", "--remove-extras", "rumo-gamma"
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("passed to both", result.stderr)
        for home in self.homes.values():
            self.assertFalse(home.exists())

    def test_option_without_value_fails_before_any_change(self) -> None:
        for option in ("--repo", "--extras", "--remove-extras"):
            result = self.run_installer(option)

            self.assertEqual(result.returncode, 1, option)
            self.assertIn(f"Missing value for {option}", result.stderr)
            for home in self.homes.values():
                self.assertFalse(home.exists())

    def test_uninstall_rejects_dry_run_as_a_home_value(self) -> None:
        for home in self.homes.values():
            for name in CORE_SKILLS:
                self.create_link(home / "skills" / name, self.repo / "skills" / name)

        result = self.run_installer("--uninstall", "--codex-home", "--dry-run")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Missing value for --codex-home; nothing was changed.", result.stderr)
        for client in self.homes:
            for name in CORE_SKILLS:
                self.assert_links_to(client, name, "skills")

    def test_unknown_extra_fails_before_pull(self) -> None:
        (self.repo / ".git").mkdir()
        result = self.run_installer("--extras", "rumo-missing", "--dry-run", pull=True)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown optional skill: rumo-missing", result.stderr)
        self.assertNotIn("pull --ff-only", result.stdout)

    def test_post_pull_failure_warns_that_linked_content_may_be_updated(self) -> None:
        (self.repo / ".git").mkdir()
        fake_bin = self.temp_root / "bin"
        fake_bin.mkdir()
        fake_git = fake_bin / "git"
        fake_git.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_git.chmod(0o755)
        foreign = self.temp_root / "foreign" / "rumo-alpha"
        foreign.mkdir(parents=True)
        conflict = self.homes["claude"] / "skills" / "rumo-alpha"
        self.create_link(conflict, foreign)

        result = self.run_installer(
            pull=True,
            env={
                **os.environ,
                "HOME": str(self.temp_root),
                "PATH": str(fake_bin) + os.pathsep + os.environ["PATH"],
            },
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Skill link preflight failed", result.stdout + result.stderr)
        self.assertIn("existing skill links may already serve updated content", result.stdout + result.stderr)

    def test_stale_repository_links_are_removed(self) -> None:
        for home in self.homes.values():
            skills = home / "skills"
            for name in ("rumo-old-alpha", "rumo-gamma"):
                self.create_link(skills / name, self.repo / "skills" / name)

        result = self.run_installer()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Removed stale link rumo-old-alpha.", result.stdout)
        self.assertIn("rumo-gamma is optional now", result.stdout)
        for client in self.homes:
            self.assertEqual(self.installed(client), sorted(CORE_SKILLS))

    def test_upgrade_moves_same_name_skill_to_requested_extra(self) -> None:
        for home in self.homes.values():
            self.create_link(home / "skills" / "rumo-gamma", self.repo / "skills" / "rumo-gamma")

        result = self.run_installer("--extras", "rumo-gamma")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for client in self.homes:
            self.assert_links_to(client, "rumo-gamma", "extras")

    def test_upgrade_promotes_extra_to_default_without_flags(self) -> None:
        result = self.run_installer("--extras", "rumo-gamma")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        promote_extra(self.repo, "rumo-gamma")
        for _ in range(2):
            result = self.run_installer()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for client in self.homes:
                self.assert_links_to(client, "rumo-gamma", "skills")
                self.assertEqual(self.installed(client), sorted((*CORE_SKILLS, "rumo-gamma")))
        listed = self.run_installer("--list-extras")
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        self.assertNotIn("rumo-gamma", listed.stdout)
        self.assertIn("rumo-delta", listed.stdout)

    def test_promoted_default_preserves_foreign_link_and_stops_all_clients(self) -> None:
        promote_extra(self.repo, "rumo-gamma")
        foreign = self.temp_root / "personal" / "rumo-gamma"
        foreign.mkdir(parents=True)
        self.create_link(self.homes["claude"] / "skills" / "rumo-gamma", foreign)
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Skill link preflight failed", result.stdout + result.stderr)
        self.assertEqual((self.homes["claude"] / "skills" / "rumo-gamma").resolve(), foreign.resolve())
        self.assertFalse(self.homes["codex"].exists())
        self.assertFalse(self.homes["agents"].exists())

    def test_foreign_extra_link_stops_all_clients(self) -> None:
        foreign = self.temp_root / "personal" / "rumo-gamma"
        foreign.mkdir(parents=True)
        self.create_link(self.homes["claude"] / "skills" / "rumo-gamma", foreign)

        result = self.run_installer("--extras", "rumo-gamma")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Skill link preflight failed", result.stderr)
        self.assertEqual(
            (self.homes["claude"] / "skills" / "rumo-gamma").resolve(), foreign.resolve()
        )
        self.assertFalse(self.homes["codex"].exists())

    def test_dry_run_with_extras_changes_nothing(self) -> None:
        result = self.run_installer("--extras", "rumo-gamma", "--dry-run")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("rumo-gamma", result.stdout)
        self.assertIn("Dry run finished; nothing was changed.", result.stdout)
        self.assertNotIn("installed from", result.stdout)
        for home in self.homes.values():
            self.assertFalse(home.exists())

    def test_baseline_without_helper_fails_before_any_change(self) -> None:
        result = self.run_installer("--baseline")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Baseline helper not found", result.stderr)
        for home in self.homes.values():
            self.assertFalse(home.exists())

    def test_python_preflight_rejects_old_and_hanging_candidates_before_pull(self) -> None:
        (self.repo / ".git").mkdir()
        bin_dir = minimal_bin(self.temp_root)
        slow = bin_dir / "python3"
        slow.write_text("#!/bin/sh\nexec sleep 15\n", encoding="utf-8")
        slow.chmod(0o755)
        old = bin_dir / "python"
        old.write_text('#!/bin/sh\nprintf "%s\\n" 3.10 "$0"\n', encoding="utf-8")
        old.chmod(0o755)
        result = self.run_installer(
            "--baseline", "--dry-run", pull=True, env=self.isolated_path(bin_dir), timeout=10
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("probe timed out after 3 seconds", result.stderr)
        self.assertIn("Python 3.10 is below 3.11", result.stderr)
        self.assertNotIn("pull --ff-only", result.stdout)
        self.assertFalse(any(home.exists() for home in self.homes.values()))

    def test_uninstall_removes_only_this_repository_links(self) -> None:
        result = self.run_installer("--extras", "rumo-gamma")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"Skill links in {self.homes['claude'] / 'skills'}: created=3", result.stdout)
        self.assertIn("Next: start a new session in your agent client", result.stdout)
        skills = self.homes["claude"] / "skills"
        foreign = self.temp_root / "personal" / "rumo-foreign"
        foreign.mkdir(parents=True)
        self.create_link(skills / "rumo-foreign", foreign)
        (skills / "rumo-real").mkdir()
        (skills / "other-skill").mkdir()

        result = self.run_installer("--uninstall", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"Skill links in {skills}: created=0, updated=0, unchanged=0, removed=3", result.stdout)
        self.assertEqual(self.installed("codex"), sorted((*CORE_SKILLS, "rumo-gamma")))

        result = self.run_installer("--uninstall")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Rumo skills uninstalled.", result.stdout)
        self.assertEqual(self.installed("codex"), [])
        self.assertEqual(self.installed("claude"), ["other-skill", "rumo-foreign", "rumo-real"])
        for name in CORE_SKILLS:
            self.assertTrue((self.repo / "skills" / name / "SKILL.md").is_file(), name)
        self.assertTrue((self.repo / "extras" / "rumo-gamma" / "SKILL.md").is_file())

    def test_uninstall_reports_baseline_left_in_place_when_helper_is_missing(self) -> None:
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        codex = self.homes["codex"] / "AGENTS.md"
        claude = self.homes["claude"] / "CLAUDE.md"
        content = f"{BASELINE_START}\nFixture baseline\n<!-- rumo-engineering-skills:baseline:end -->\n"
        for path in (codex, claude):
            path.write_text(content, encoding="utf-8")

        preview = self.run_installer("--uninstall", "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
        self.assertIn(str(codex), preview.stdout)
        self.assertIn(str(claude), preview.stdout)
        self.assertEqual(self.installed("codex"), sorted(CORE_SKILLS))

        result = self.run_installer("--uninstall")

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.splitlines()[-1],
            f"The baseline block in {codex}, {claude} was left in place and must be removed by hand.",
        )
        self.assertNotIn("Rumo skills uninstalled.", result.stdout)
        for client in self.homes:
            self.assertEqual(self.installed(client), [])
        for path in (codex, claude):
            self.assertEqual(path.read_text(encoding="utf-8"), content)

    def test_uninstall_rejects_install_options(self) -> None:
        self.assertEqual(self.run_installer().returncode, 0)
        for extra in (("--baseline",), ("--extras", "rumo-gamma"), ("--replace-foreign-links",)):
            result = self.run_installer("--uninstall", *extra)

            self.assertNotEqual(result.returncode, 0, extra)
            self.assertIn("--uninstall cannot be combined", result.stderr)
            self.assertEqual(self.installed("claude"), sorted(CORE_SKILLS))


if __name__ == "__main__":
    unittest.main()
