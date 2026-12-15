from __future__ import annotations

import os
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.verify_skills import (
    FORBIDDEN_TERMS_ENV,
    load_forbidden_terms,
    validate_repository,
)


class VerifySkillsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo_root = Path(self.temp_dir.name)
        skill_dir = self.repo_root / "skills" / "rumo-example"
        (skill_dir / "agents").mkdir(parents=True)
        (self.repo_root / "README.md").write_text(
            "# 中文清单\n\n简体中文 | [English](README.en.md)\n\n"
            "- `rumo-example`: 示例。\n",
            encoding="utf-8",
        )
        (self.repo_root / "README.en.md").write_text(
            "# Catalog\n\n[简体中文](README.md) | English\n\n"
            "- `rumo-example`: example.\n",
            encoding="utf-8",
        )
        (self.repo_root / "skills" / "README.md").write_text(
            "# Skills\n\n| Skill | Purpose |\n| --- | --- |\n"
            "| `rumo-example` | Example |\n",
            encoding="utf-8",
        )
        (skill_dir / "SKILL.md").write_text(
            "---\n"
            "name: rumo-example\n"
            "description: Use when validating a concrete example skill.\n"
            "---\n\n"
            "# Rumo Example\n\n"
            "Read [the reference](reference.md).\n",
            encoding="utf-8",
        )
        (skill_dir / "reference.md").write_text("# Reference\n", encoding="utf-8")
        (skill_dir / "agents" / "openai.yaml").write_text(
            "interface:\n"
            '  display_name: "Rumo Example"\n'
            '  short_description: "验证一个用于测试目录结构和元数据规则的 Rumo 示例技能"\n'
            '  default_prompt: "Use $rumo-example to validate this example."\n',
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def assert_error_contains(self, expected: str) -> None:
        errors = validate_repository(self.repo_root)
        self.assertTrue(any(expected in error for error in errors), errors)

    def test_accepts_valid_repository(self) -> None:
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_accepts_folded_description(self) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").replace(
                "description: Use when validating a concrete example skill.",
                "description: >\n  Use when validating a concrete example skill.",
            ),
            encoding="utf-8",
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def replace_description(self, description: str) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").replace(
                "description: Use when validating a concrete example skill.",
                f"description: {description}",
            ),
            encoding="utf-8",
        )

    def test_rejects_unquoted_chinese_in_description_and_body(self) -> None:
        skill = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        self.replace_description('"Use for 中文 prose."')
        self.append_to_skill('Use "示例" and `例子` then 中文.\n“未闭合\n')
        errors = validate_repository(self.repo_root)
        self.assertEqual(errors, [
            f"{skill}:{line}: Chinese text outside a quoted example" for line in (3, 9, 10)
        ])

    def test_checks_extra_block_description_and_text_after_fence(self) -> None:
        skill = self.add_extra() / "SKILL.md"
        skill.write_text(
            "---\nname: rumo-optional\ndescription: >-\n  Use for “示例”\n  and 中文.\n"
            "label: 中文\n---\n\n   ```text\n   示例\n   ```\n中文\n",
            encoding="utf-8",
        )
        self.assertEqual(validate_repository(self.repo_root), [
            f"{skill}:{line}: Chinese text outside a quoted example" for line in (5, 12)
        ])

    def test_allows_quoted_chinese_and_reference_prose(self) -> None:
        self.replace_description('Use for "任务", “复盘” or `报告`.')
        self.append_to_skill('“甲” "乙" `丙` ``含`字符``\n```text\n示例\n第二行\n```\n')
        reference = self.repo_root / "skills" / "rumo-example" / "reference.md"
        reference.write_text("参考资料\n", encoding="utf-8")
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_unclosed_backtick_fence_does_not_hide_prose(self) -> None:
        self.append_to_skill("```text\n未闭合\n")
        self.assert_error_contains("SKILL.md:10: Chinese text outside a quoted example")

    def test_rejects_attribution_notes_in_skill_markdown(self) -> None:
        skill = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        self.append_to_skill("AdApTeD from a guide.\n")
        reference = self.add_extra() / "references" / "notes.md"
        reference.parent.mkdir()
        reference.write_text(
            "Inspired by A\nCredit to B\nCREDITS TO C\nCourtesy of D\n"
            "原作者甲\n改编自乙\n参考自丙\n借鉴自丁\n", encoding="utf-8",
        )
        self.assertCountEqual(validate_repository(self.repo_root), [
            f"{skill}:9: attribution note",
            *(f"{reference}:{line}: attribution note" for line in range(1, 9)),
        ])

    def test_ignores_attribution_lookalikes_and_root_documents(self) -> None:
        self.append_to_skill("Credit tokens, discredit to, and adapted inputs.\n")
        (self.repo_root / "notes.md").write_text("Inspired by a guide.\n", encoding="utf-8")
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_unquoted_values_that_are_not_yaml_plain_scalars(self) -> None:
        cases = {
            "Use when testing: a colon followed by a space.": "contains ': '",
            "Use when testing #comments after a space.": "contains ' #'",
            "[Use] when testing a leading bracket.": "starts with the YAML indicator '['",
            "- Use when testing a leading dash.": "starts with the YAML indicator '-'",
        }
        for description, expected in cases.items():
            with self.subTest(description=description):
                self.tearDown()
                self.setUp()
                self.replace_description(description)
                self.assert_error_contains(expected)

    def test_accepts_quoted_value_and_plain_colon_without_space(self) -> None:
        for description in (
            '"Use when testing: a quoted colon."',
            "Use when testing a ratio like 3:1 or a URL like https://example.com.",
        ):
            with self.subTest(description=description):
                self.tearDown()
                self.setUp()
                self.replace_description(description)
                self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_frontmatter_name_mismatch(self) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").replace(
                "name: rumo-example", "name: rumo-other"
            ),
            encoding="utf-8",
        )
        self.assert_error_contains("does not match")

    def test_rejects_broken_relative_link(self) -> None:
        (self.repo_root / "skills" / "rumo-example" / "reference.md").unlink()
        self.assert_error_contains("broken relative link")

    def test_rejects_broken_link_in_root_document(self) -> None:
        (self.repo_root / "CONTRIBUTING.md").write_text(
            "# Contributing\n\nSee [the guide](missing.md).\n", encoding="utf-8"
        )
        self.assert_error_contains("broken relative link")

    def test_ignores_broken_links_in_vendored_dependencies(self) -> None:
        dependency_skill = (
            self.repo_root
            / "skills"
            / "rumo-example"
            / "node_modules"
            / "third-party"
            / "SKILL.md"
        )
        dependency_skill.parent.mkdir(parents=True)
        dependency_skill.write_text(
            "# Third-party skill\n\n[missing](missing.md)\n", encoding="utf-8"
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_stale_readme_inventory(self) -> None:
        readme_path = self.repo_root / "skills" / "README.md"
        readme_path.write_text(
            readme_path.read_text(encoding="utf-8")
            + "| `rumo-missing` | Missing |\n",
            encoding="utf-8",
        )
        self.assert_error_contains("lists nonexistent skills")

    def test_rejects_stale_chinese_readme_inventory(self) -> None:
        readme_path = self.repo_root / "README.md"
        readme_path.write_text(
            readme_path.read_text(encoding="utf-8")
            + "- `rumo-missing`: 不存在的技能。\n",
            encoding="utf-8",
        )
        self.assert_error_contains("lists nonexistent skills")

    def test_rejects_invalid_openai_metadata(self) -> None:
        metadata_path = (
            self.repo_root / "skills" / "rumo-example" / "agents" / "openai.yaml"
        )
        metadata_path.write_text(
            metadata_path.read_text(encoding="utf-8").replace(
                "$rumo-example", "$wrong-skill"
            ),
            encoding="utf-8",
        )
        self.assert_error_contains("default_prompt must mention $rumo-example")

    def test_rejects_interface_fields_under_other_mappings(self) -> None:
        path = self.repo_root / "skills" / "rumo-example" / "agents" / "openai.yaml"
        original = path.read_text(encoding="utf-8")
        for key in ("display_name", "short_description", "default_prompt"):
            with self.subTest(field=key):
                field = next(line for line in original.splitlines() if line.startswith(f"  {key}:"))
                misplaced = original.replace(field + "\n", "") + f"policy:\n{field}\n"
                path.write_text(misplaced, encoding="utf-8")
                self.assert_error_contains(f"{key} must be a direct field of the interface mapping")

    def test_rejects_skill_without_final_newline(self) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8"
        )
        self.assert_error_contains("file must end with a newline")

    def write_terms(self, content: str) -> Path:
        terms_path = Path(self.temp_dir.name).parent / f"{self.repo_root.name}-terms.txt"
        terms_path.write_text(content, encoding="utf-8")
        self.addCleanup(terms_path.unlink)
        return terms_path

    def test_rejects_private_forbidden_term_without_echoing_it(self) -> None:
        (self.repo_root / "public-note.md").write_text(
            "Deployed by AcmeCorp to host 192.0.2.17.\n", encoding="utf-8"
        )
        terms_path = self.write_terms("# private\nacmecorp\n")
        with mock.patch.dict(os.environ, {FORBIDDEN_TERMS_ENV: str(terms_path)}):
            load_errors: list[str] = []
            terms = load_forbidden_terms(load_errors)
        self.assertEqual(load_errors, [])

        errors = validate_repository(self.repo_root, terms)

        self.assertTrue(any("matched a private forbidden term" in e for e in errors), errors)
        self.assertFalse(any("acmecorp" in e.lower() for e in errors), errors)

    def test_forbidden_regex_terms(self) -> None:
        (self.repo_root / "public-note.md").write_text(
            "Host 192.0.2.17 is internal.\n", encoding="utf-8"
        )
        terms_path = self.write_terms("re:\\b192\\.0\\.2\\.\\d{1,3}\\b\n")
        with mock.patch.dict(os.environ, {FORBIDDEN_TERMS_ENV: str(terms_path)}):
            terms = load_forbidden_terms([])

        errors = validate_repository(self.repo_root, terms)

        self.assertTrue(any("matched a private forbidden term" in e for e in errors), errors)

    def test_missing_explicit_terms_file_is_an_error(self) -> None:
        missing = Path(self.temp_dir.name) / "absent-terms.txt"
        errors: list[str] = []
        with mock.patch.dict(os.environ, {FORBIDDEN_TERMS_ENV: str(missing)}):
            self.assertEqual(load_forbidden_terms(errors), [])
        self.assertTrue(any("points to a missing file" in e for e in errors), errors)

    def test_rejects_overlong_description(self) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        skill_path.write_text(
            skill_path.read_text(encoding="utf-8").replace(
                "description: Use when validating a concrete example skill.",
                "description: Use when " + "x" * 1030,
            ),
            encoding="utf-8",
        )
        self.assert_error_contains("description must contain at most 1024 characters")

    def test_rejects_description_over_word_budget(self) -> None:
        self.replace_description("Use when" + " checking" * 99)
        self.assert_error_contains("description must contain at most 100 words")

    def test_accepts_description_at_word_budget(self) -> None:
        self.replace_description("Use when" + " checking" * 98)
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_missing_script_path_in_backticks(self) -> None:
        with (self.repo_root / "skills" / "rumo-example" / "reference.md").open("a", encoding="utf-8") as handle:
            handle.write("\nRun `python scripts/missing.py --check`.\n")
        self.assert_error_contains("reference.md:3: script not found in this skill: scripts/missing.py")

    def test_resolves_script_paths_from_the_skill_directory(self) -> None:
        skill_dir = self.repo_root / "skills" / "rumo-example"
        (skill_dir / "scripts").mkdir()
        (skill_dir / "scripts" / "tool.py").write_text("ARGS = ['--check']\n", encoding="utf-8")
        (skill_dir / "reference.md").write_text(
            "# Reference\n\nRun `python scripts/tool.py --check` or `scripts/tool.py`.\n", encoding="utf-8"
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def write_tool_and_reference(self, reference: str) -> Path:
        skill_dir = self.repo_root / "skills" / "rumo-example"
        (skill_dir / "scripts").mkdir()
        (skill_dir / "scripts" / "tool.py").write_text(
            'parser.add_argument("--check")\n'
            "parser.add_argument('--window', action=argparse.BooleanOptionalAction)\n",
            encoding="utf-8",
        )
        path = skill_dir / "reference.md"
        path.write_text(reference, encoding="utf-8")
        return path

    def test_accepts_documented_script_options_that_exist(self) -> None:
        self.write_tool_and_reference(
            "# Reference\n\nRun `tool.py --check --no-window --help` and check --other prose.\n"
            "```bash\npython scripts/tool.py --check --window\n```\n"
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_documented_script_options_missing_from_the_script(self) -> None:
        reference = self.write_tool_and_reference(
            "# Reference\n\nRun `scripts/tool.py --check --missing`.\n"
            "~~~\npython scripts/tool.py --gone\n~~~\n"
        )
        self.assertEqual(validate_repository(self.repo_root), [
            f"{reference}:3: tool.py has no option --missing",
            f"{reference}:5: tool.py has no option --gone",
        ])

    def test_accepts_valid_heading_anchors(self) -> None:
        skill_dir = self.repo_root / "skills" / "rumo-example"
        (skill_dir / "reference.md").write_text(
            "# Reference\n\n## Run `tool` Now!\n\n## Run `tool` Now!\n\n## 中文 标题 ##\n\n"
            "See [a](#run-tool-now), [b](#run-tool-now-1), [c](#中文-标题), [d](<#Reference>).\n",
            encoding="utf-8",
        )
        self.append_to_skill("See [e](reference.md#run-tool-now-1) and [f](#rumo-example).\n")
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_broken_heading_anchors(self) -> None:
        skill_dir = self.repo_root / "skills" / "rumo-example"
        reference = skill_dir / "reference.md"
        reference.write_text(
            "# Reference\n\n```text\n# Fake\n```\n\nSee [a](#fake) and [b](#reference-1).\n",
            encoding="utf-8",
        )
        self.append_to_skill("See [c](reference.md#missing).\n")
        self.assertCountEqual(validate_repository(self.repo_root), [
            f"{reference}: broken heading anchor: #fake",
            f"{reference}: broken heading anchor: #reference-1",
            f"{skill_dir / 'SKILL.md'}: broken heading anchor: reference.md#missing",
        ])

    def set_manual_only(self, *, frontmatter: bool, metadata: bool) -> None:
        skill_dir = self.repo_root / "skills" / "rumo-example"
        if frontmatter:
            skill_path = skill_dir / "SKILL.md"
            skill_path.write_text(
                skill_path.read_text(encoding="utf-8").replace(
                    "name: rumo-example\n",
                    "name: rumo-example\ndisable-model-invocation: true\n",
                ),
                encoding="utf-8",
            )
        if metadata:
            metadata_path = skill_dir / "agents" / "openai.yaml"
            metadata_path.write_text(
                metadata_path.read_text(encoding="utf-8")
                + "policy:\n  allow_implicit_invocation: false\n",
                encoding="utf-8",
            )

    def test_accepts_manual_only_in_both_clients(self) -> None:
        self.set_manual_only(frontmatter=True, metadata=True)
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_manual_only_only_in_frontmatter(self) -> None:
        self.set_manual_only(frontmatter=True, metadata=False)
        self.assert_error_contains("manual-only invocation must be set in both")

    def test_rejects_manual_only_only_in_metadata(self) -> None:
        self.set_manual_only(frontmatter=False, metadata=True)
        self.assert_error_contains("manual-only invocation must be set in both")

    def test_rejects_private_key_material(self) -> None:
        private_key_marker = "-----BEGIN " + "PRIVATE KEY-----"
        (self.repo_root / "leaked.txt").write_text(
            f"{private_key_marker}\nredacted\n-----END PRIVATE KEY-----\n",
            encoding="utf-8",
        )
        self.assert_error_contains("possible private key or access token")

    def test_rejects_access_tokens_with_their_service_prefixes(self) -> None:
        for prefix, length in (("ghp_", 36), ("github_pat_", 82), ("glpat-", 20), ("sk-", 20)):
            with self.subTest(prefix=prefix):
                (self.repo_root / "leaked.txt").write_text(
                    prefix + "A" * length + "\n", encoding="utf-8"
                )
                self.assert_error_contains("possible private key or access token")

    def test_short_access_token_placeholders_are_allowed(self) -> None:
        (self.repo_root / "example.txt").write_text(
            "\n".join(prefix + "example" for prefix in ("ghp_", "github_pat_", "glpat-", "sk-")),
            encoding="utf-8",
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_plaintext_credential_filename(self) -> None:
        (self.repo_root / "credentials.md").write_text("redacted\n", encoding="utf-8")
        self.assert_error_contains("plaintext credential file must not be tracked")

    def test_ignores_ignored_plaintext_credential_filename(self) -> None:
        (self.repo_root / ".gitignore").write_text("credentials.md\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo_root), "init", "--quiet"], check=True)
        subprocess.run(["git", "-C", str(self.repo_root), "add", "."], check=True)
        (self.repo_root / "credentials.md").write_text("local-only\n", encoding="utf-8")

        self.assertEqual(validate_repository(self.repo_root), [])

        subprocess.run(
            ["git", "-C", str(self.repo_root), "add", "-f", "credentials.md"],
            check=True,
        )
        self.assert_error_contains("plaintext credential file must not be tracked")

    def test_rejects_invalid_json_file(self) -> None:
        invalid = self.repo_root / "skills" / "rumo-example" / "settings.json"
        invalid.write_text('{"broken":\n', encoding="utf-8")
        self.assert_error_contains("invalid UTF-8 JSON")

    def write_plugin(self, version: str, changelog: str | None) -> None:
        (self.repo_root / ".claude-plugin").mkdir()
        (self.repo_root / ".claude-plugin" / "plugin.json").write_text(
            f'{{"name": "fixture", "version": "{version}"}}\n', encoding="utf-8"
        )
        if changelog is not None:
            (self.repo_root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")

    def test_accepts_plugin_version_with_changelog_section(self) -> None:
        self.write_plugin("1.2.0", "# Changes\n\n## 1.2.0 - 2026-01-01\n\n- First.\n")
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_plugin_version_without_changelog_section(self) -> None:
        self.write_plugin("1.3.0", "# Changes\n\n## 1.2.0 - 2026-01-01\n\n- See 1.3.0 later.\n")
        self.assert_error_contains("add a '## 1.3.0' section")

    def test_rejects_plugin_version_without_changelog(self) -> None:
        self.write_plugin("1.3.0", None)
        self.assert_error_contains("add a '## 1.3.0' section")

    def test_rejects_non_semver_plugin_version(self) -> None:
        self.write_plugin("v1", "## v1\n")
        self.assert_error_contains("version must be a semantic version")

    def add_extra(self, name: str = "rumo-optional") -> Path:
        extra_dir = self.repo_root / "extras" / name
        extra_dir.mkdir(parents=True)
        (extra_dir / "SKILL.md").write_text(
            "---\n"
            f"name: {name}\n"
            "description: Use when validating an optional example skill.\n"
            "---\n\n"
            "# Optional\n",
            encoding="utf-8",
        )
        for readme in (
            self.repo_root / "README.md",
            self.repo_root / "README.en.md",
            self.repo_root / "skills" / "README.md",
        ):
            with readme.open("a", encoding="utf-8") as handle:
                handle.write(f"\n## Extras\n\n- `{name}`: optional.\n")
        return extra_dir

    def append_to_skill(self, text: str) -> None:
        skill_path = self.repo_root / "skills" / "rumo-example" / "SKILL.md"
        with skill_path.open("a", encoding="utf-8") as handle:
            handle.write(text)

    def test_accepts_optional_extra(self) -> None:
        self.add_extra()
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_cross_skill_reference_rejects_missing_script(self) -> None:
        extra = self.add_extra()
        (extra / "guide.md").write_text(
            "Run `../rumo-example/scripts/missing.py`.\n", encoding="utf-8"
        )
        self.assert_error_contains("guide.md:1: missing cross-skill target: ../rumo-example/scripts/missing.py")

    def test_cross_skill_reference_rejects_default_dependency_on_extra(self) -> None:
        scripts = self.add_extra() / "scripts"
        scripts.mkdir()
        (scripts / "tool.py").touch()
        self.append_to_skill("Run ../rumo-optional/scripts/tool.py.\n")
        self.assert_error_contains("default skills must not reference optional extras: ../rumo-optional/scripts/tool.py")

    def test_cross_skill_reference_resolves_installed_sibling_from_nested_guide(self) -> None:
        extra = self.add_extra()
        guide = extra / "references" / "usage.md"
        guide.parent.mkdir()
        scripts = self.repo_root / "skills/rumo-example/scripts"
        (scripts / "helpers").mkdir(parents=True)
        (scripts / "helpers/run.py").touch()
        guide.write_text("See ../rumo-example/scripts/ and run `../rumo-example/scripts/helpers/run.py`.\n", encoding="utf-8")
        self.assertEqual(validate_repository(self.repo_root), [])
        guide.write_text("See ../rumo-example/scripts/helpers/run.py/ for tools.\n", encoding="utf-8")
        self.assert_error_contains("missing cross-skill target: ../rumo-example/scripts/helpers/run.py/")

    def test_rejects_extra_missing_from_inventory(self) -> None:
        self.add_extra()
        (self.repo_root / "README.md").write_text(
            "# Catalog\n\n- `rumo-example`: example.\n", encoding="utf-8"
        )
        self.assert_error_contains("missing skills: rumo-optional")

    def test_rejects_extra_listed_with_default_skills(self) -> None:
        self.add_extra()
        readme = self.repo_root / "skills" / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8").replace("## Extras\n", ""),
            encoding="utf-8",
        )
        self.assert_error_contains(
            "lists optional skills outside the Extras section: rumo-optional"
        )

    def test_rejects_default_skill_listed_under_extras(self) -> None:
        self.add_extra()
        readme = self.repo_root / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8").replace("- `rumo-example`: 示例。\n", "")
            + "- `rumo-example`: 示例。\n",
            encoding="utf-8",
        )
        self.assert_error_contains("lists default skills under Extras: rumo-example")

    def test_rejects_name_in_both_roots(self) -> None:
        self.add_extra("rumo-example")
        self.assert_error_contains("defined in both skills/ and extras/")

    def test_rejects_default_skill_link_to_extra(self) -> None:
        self.add_extra()
        self.append_to_skill("See [optional](../../extras/rumo-optional/SKILL.md).\n")
        self.assert_error_contains("must not link to optional extras")

    def test_rejects_default_skill_angle_bracket_link_to_extra(self) -> None:
        extra = self.add_extra()
        (extra / "guide with spaces.md").write_text("# Example\n", encoding="utf-8")
        self.append_to_skill('See [optional](<../../extras/rumo-optional/guide with spaces.md#example> "Guide").\n')
        self.assert_error_contains("must not link to optional extras: ../../extras/rumo-optional/guide with spaces.md")

    def test_rejects_default_skill_reference_link_to_extra(self) -> None:
        self.add_extra()
        self.append_to_skill('See [optional][Guide Ref].\n\n[guide ref]: ../../extras/rumo-optional/SKILL.md "Guide"\n')
        self.assert_error_contains("must not link to optional extras: ../../extras/rumo-optional/SKILL.md")

    def test_accepts_angle_bracket_and_reference_links_to_default_files(self) -> None:
        self.append_to_skill('See [angle](<reference.md>) and [reference][ref].\n\n[ref]: <reference.md#reference>\n')
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_does_not_treat_markdown_code_examples_as_links(self) -> None:
        self.append_to_skill(
            'Use `[title](<relative path>)` in the template.\n\n'
            '```markdown\n'
            '[title](<relative path>)\n'
            '[caption][example]\n\n[example]: missing-example.md\n'
            '```\n\n'
            'See [`the reference`](reference.md).\n'
        )
        self.assertEqual(validate_repository(self.repo_root), [])

    def test_rejects_license_file_inside_skill(self) -> None:
        (self.repo_root / "skills" / "rumo-example" / "LICENSE.vendor").write_text(
            "license text\n", encoding="utf-8"
        )
        self.assert_error_contains("do not ship separate license files")

    def test_rejects_oversized_default_skill(self) -> None:
        self.append_to_skill("line\n" * 150)
        self.assert_error_contains("keep it within 150")

    def test_allows_longer_extra_skill(self) -> None:
        extra_dir = self.add_extra()
        with (extra_dir / "SKILL.md").open("a", encoding="utf-8") as handle:
            handle.write("line\n" * 150)
        self.assertEqual(validate_repository(self.repo_root), [])


if __name__ == "__main__":
    unittest.main()
