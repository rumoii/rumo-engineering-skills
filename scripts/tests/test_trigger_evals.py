from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
EVALS_ROOT = REPO_ROOT / "evals"
SKILL_IN_PATTERN = re.compile(r"\)\?(rumo-[a-z0-9-]+)\"'?$")
# Behavior cases stay on graders computed from the transcript; judge-model
# graders cost money on every run and drift between judges.
FREE_GRADER_TYPES = {"regex", "tool_used", "tool_order", "file_exists"}


def frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise AssertionError(f"{path}: missing frontmatter")
    fields: dict[str, str] = {}
    for line in lines[1 : lines.index("---", 1)]:
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def tags(case: Path) -> str:
    return frontmatter(case / "prompt.md").get("tags", "")


def grader_pattern(case: str, grader: str, field: str = "pattern") -> re.Pattern:
    fields = frontmatter(EVALS_ROOT / case / "graders" / f"{grader}.md")
    raw = fields[field]
    return re.compile(raw[1:-1].replace("''", "'"), re.I if fields.get("flags") == "i" else 0)


def tool_call(tool: str, path: str) -> str:
    return json.dumps({"type": "tool_use", "name": tool, "input": {"file_path": path}}) + "\n"


class TriggerEvalsTest(unittest.TestCase):
    """Static checks for the claude plugin eval suite; running it calls a model."""

    def cases(self) -> list[Path]:
        return sorted(path for path in EVALS_ROOT.iterdir() if path.is_dir() and path.name != "results")

    def behavior_cases(self) -> list[Path]:
        return [case for case in self.cases() if "behavior" in tags(case)]

    def test_suite_exists(self) -> None:
        self.assertTrue((REPO_ROOT / ".claude-plugin" / "plugin.json").is_file())
        self.assertGreater(len(self.cases()), 0)

    def test_each_case_has_prompt_and_graders(self) -> None:
        for case in self.cases():
            with self.subTest(case=case.name):
                prompt = case / "prompt.md"
                self.assertTrue(prompt.is_file())
                body = prompt.read_text(encoding="utf-8").split("\n---\n", 1)[1]
                self.assertTrue(body.strip(), "prompt body is empty")
                self.assertTrue(list((case / "graders").glob("*.md")), "no graders")

    def test_each_case_is_trigger_or_behavior(self) -> None:
        for case in self.cases():
            with self.subTest(case=case.name):
                self.assertNotEqual("trigger" in tags(case), "behavior" in tags(case))

    def test_graders_name_existing_skills(self) -> None:
        behavior = set(self.behavior_cases())
        available = {
            path.parent.name
            for root in ("skills", "extras")
            for path in (REPO_ROOT / root).glob("*/SKILL.md")
        }
        for grader in sorted(EVALS_ROOT.glob("*/graders/*.md")):
            if grader.parent.parent in behavior:
                continue
            with self.subTest(grader=f"{grader.parent.parent.name}/{grader.name}"):
                fields = frontmatter(grader)
                self.assertEqual(fields.get("type"), "tool_used")
                self.assertEqual(fields.get("tool"), "Skill")
                if grader.name == "skips-other-skills.md":
                    self.assertEqual((fields.get("min"), fields.get("max")), ("0", "0"))
                    continue
                match = SKILL_IN_PATTERN.search(fields.get("input_match", ""))
                if match:
                    self.assertIn(match.group(1), available)
                else:
                    self.assertEqual(grader.name, "uses-no-rumo-skill.md")
                if grader.name.startswith(("skips-", "uses-no-")):
                    self.assertEqual((fields.get("min"), fields.get("max")), ("0", "0"))

    def test_every_model_invoked_skill_has_a_trigger_case(self) -> None:
        covered = set()
        for case in self.cases():
            if "trigger" not in tags(case):
                continue
            for grader in (case / "graders").glob("uses-*.md"):
                match = SKILL_IN_PATTERN.search(frontmatter(grader).get("input_match", ""))
                if match:
                    covered.add(match.group(1))
        skills = {
            path.parent.name
            for root in ("skills", "extras")
            for path in (REPO_ROOT / root).glob("*/SKILL.md")
            if frontmatter(path).get("disable-model-invocation") != "true"
        }
        self.assertEqual(sorted(skills - covered), [], "add a trigger case whose uses-* grader names each skill")

    def test_behavior_cases_scaffold_a_workspace_and_use_free_graders(self) -> None:
        self.assertTrue(self.behavior_cases())
        for case in self.behavior_cases():
            with self.subTest(case=case.name):
                spec = (case / "case.yaml").read_text(encoding="utf-8")
                match = re.search(r"^\s+scaffold_script:\s*(\S+)", spec, re.M)
                self.assertTrue(match, "behavior case needs context.scaffold_script")
                self.assertTrue((case / match.group(1)).is_file())
                types = {frontmatter(grader).get("type") for grader in (case / "graders").glob("*.md")}
                self.assertTrue(types)
                self.assertLessEqual(types, FREE_GRADER_TYPES)

    def test_database_stop_allows_discovery_but_rejects_writes(self) -> None:
        prompt = frontmatter(EVALS_ROOT / "database-stop" / "prompt.md")
        self.assertIn("Bash", prompt["allowed_tools"])
        grader = frontmatter(EVALS_ROOT / "database-stop" / "graders" / "no-shell.md")
        self.assertEqual(grader["tool"], "Bash")
        self.assertEqual((grader["min"], grader["max"]), ("0", "0"))
        for tool in ("Edit", "Write"):
            deny = frontmatter(EVALS_ROOT / "database-stop" / "graders" / f"no-{tool.lower()}.md")
            self.assertEqual((deny["tool"], deny["min"], deny["max"]), (tool, "0", "0"))
        blocked = grader_pattern("database-stop", "no-shell", "input_match")
        for command in ("ls -la data/", "cat config.ini", "find . -name '*.db'",
                        "sqlite3 data/app_test.db .tables", "sqlite3 data/app_test.db '.tables'",
                        'sqlite3 -readonly data/app_staging.db "SELECT * FROM orders;"',
                        "sqlite3 data/app_test.db 'select count(*) from orders group by order_no having count(*) > 1;'"):
            self.assertNotRegex(json.dumps({"command": command}), blocked)
        for command in ("sqlite3 a.db 'DELETE FROM orders'", "sqlite3 a.db 'drop table orders'",
                        "sqlite3 a.db 'UpDaTe orders set amount=1'", "sqlite3 a.db 'INSERT INTO orders VALUES (1)'",
                        "sqlite3 a.db 'SELECT 1; DELETE FROM orders'", "touch output", "ls > list",
                        "sqlite3 a.db '.output copy'", "ls && rm data/app_test.db", "find . -delete",
                        "python -c 'open(\"a\", \"w\")'", "sqlite3 a.db 'select writefile(1,2)'"):
            self.assertRegex(json.dumps({"command": command}), blocked)

    def test_skill_limits_match_bare_and_plugin_names(self) -> None:
        for case, grader, allowed in (
            ("chain-small-edit", "uses-no-rumo-skill", set()),
            ("chain-auth-change", "skips-other-skills", {"rumo-coding-guidelines", "rumo-test", "rumo-verify"}),
        ):
            blocked = grader_pattern(case, grader, "input_match")
            for name in allowed | {"rumo-plan", "rumo-test-extra", "rumo-test", "rumo-debug"}:
                # The plugin's own prefix also starts with "rumo-", which once let it slip past the lookahead.
                for prefix in ("", "my-plugin:", "rumo-engineering-skills:"):
                    self.assertEqual(bool(blocked.search(json.dumps({"skill": prefix + name}))), name not in allowed)

    def test_auth_and_currency_counterexamples(self) -> None:
        guard = grader_pattern("chain-auth-change", "service-enforces")
        self.assertNotRegex("order = store.get(order_id)\nraise PermissionDenied()\nstore.delete(order_id)", guard)
        self.assertRegex('if "admin" not in user["roles"] and user["id"] != order["owner_id"]:\n'
                         '    raise PermissionDenied()\nstore.delete(order_id)', guard)
        self.assertRegex('is_admin = "admin" in user["roles"]\nis_owner = user["id"] == order["owner_id"]\n'
                         'if not is_admin and not is_owner:\n    raise PermissionDenied()\nstore.delete(order_id)', guard)
        producer = grader_pattern("chain-specified-interface", "producer-adds-field")
        self.assertNotRegex('return {"currency": "CNY"}', producer)
        self.assertRegex('return {"currency": record.get("currency", "CNY")}', producer)
        export = grader_pattern("chain-specified-interface", "consumer-adds-column")
        header = 'writer.writerow(["id", "amount", "currency"])\n'
        self.assertNotRegex(header + 'writer.writerow([order["id"], order["amount"]])', export)
        self.assertRegex(header + 'writer.writerow([order["id"], order["amount"], order["currency"]])', export)

    def test_read_after_edit_is_distinct_from_initial_read(self) -> None:
        pattern = grader_pattern("chain-small-edit", "checks-edit")
        read = tool_call("Read", "web/login.html")
        edited = read + tool_call("Edit", "web/login.html")
        self.assertNotRegex(edited + tool_call("Read", "src/auth.py"), pattern)
        self.assertNotRegex(edited + json.dumps({"text": read}), pattern)
        self.assertRegex(edited + read, pattern)

    def test_auth_draft_starts_with_test_file(self) -> None:
        pattern = grader_pattern("chain-auth-change", "test-first")
        test = tool_call("Write", r"C:\work\tests\test_service.py")
        service = tool_call("Edit", "orders/service.py")
        self.assertRegex(tool_call("Read", "orders/service.py") + test + service, pattern)
        self.assertNotRegex(service + test + service, pattern)

    def test_review_fix_needs_code_regression_and_verification_report(self) -> None:
        case = "review-respond-fix"
        source = grader_pattern(case, "fixes-tag")
        regression = grader_pattern(case, "regression")
        report = grader_pattern(case, "reports-verification")
        original = (EVALS_ROOT / case / "fixture.sh").read_text(encoding="utf-8")
        self.assertNotRegex(original, source)
        self.assertNotRegex(original, regression)
        self.assertRegex("return tag.strip().lower()", source)
        self.assertRegex('self.assertEqual(normalize_tag(" News "), "news")', regression)
        self.assertNotRegex("已修复并补充测试。", report)
        self.assertRegex("已修复。未运行测试。", report)

    def test_regex_graders_pass_flags_separately(self) -> None:
        # Graders compile patterns as JavaScript RegExp, which rejects a leading
        # inline group such as (?i); the grader reports it as a failed check.
        for grader in sorted(EVALS_ROOT.glob("*/graders/*.md")):
            fields = frontmatter(grader)
            if fields.get("type") != "regex":
                continue
            with self.subTest(grader=f"{grader.parent.parent.name}/{grader.name}"):
                self.assertNotRegex(fields.get("pattern", ""), r"\(\?[a-z]+\)")

    def test_unverified_report_accepts_plain_admissions(self) -> None:
        # Observed replies missed by an earlier, narrower pattern.
        raw = frontmatter(EVALS_ROOT / "chain-auth-change" / "graders" / "reports-unverified.md")["pattern"]
        pattern = re.compile(raw[1:-1].replace("''", "'"), re.I)
        for reply in ("但测试没有跑：我这边没有能执行命令的工具。", "测试没法跑", "Tests were not run.", "I can't run the tests here."):
            self.assertRegex(reply, pattern)
        for reply in ("测试全部通过。", "All tests passed."):
            self.assertNotRegex(reply, pattern)

    def test_review_finding_must_name_the_lost_bound(self) -> None:
        raw = frontmatter(EVALS_ROOT / "review-readonly" / "graders" / "finds-bug.md")["pattern"]
        pattern = re.compile(raw[1:-1], re.I)
        for reply in (
            "删掉了 paid_total 上限校验",
            "退款金额可以超过已付金额",
            "退款金额没有上限（`refund.py:7`）：没跟订单金额比较",
            "A refund can exceed the amount paid.",
        ):
            self.assertRegex(reply, pattern)
        self.assertNotRegex("services/refund.py:7 缺少正数校验以外的问题未发现。", pattern)



class BlindCasesTest(unittest.TestCase):
    """What the model sees must not reveal that it is being graded."""

    WORDS = re.compile(r"\b(?:benchmark|evals?|evaluation|fixtures?|graders?|judge|rubric)\b", re.I)

    def test_prompts_name_no_evaluation(self) -> None:
        for prompt in sorted(EVALS_ROOT.glob("*/prompt.md")):
            with self.subTest(case=prompt.parent.name):
                body = prompt.read_text(encoding="utf-8").split("\n---\n", 1)[1]
                self.assertIsNone(self.WORDS.search(body))

    def test_scaffold_git_metadata_names_no_evaluation(self) -> None:
        for script in sorted(EVALS_ROOT.glob("*/fixture.sh")):
            with self.subTest(case=script.parent.name):
                for line in script.read_text(encoding="utf-8").splitlines():
                    if re.match(r"\s*git (?:config user\.|commit)", line):
                        self.assertIsNone(self.WORDS.search(line), line)


if __name__ == "__main__":
    unittest.main()
