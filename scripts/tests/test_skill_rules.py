from __future__ import annotations

import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]

# Pin only boundaries on irreversible or unauthorized actions.
RULES = {
    "skills/rumo-coding-guidelines/SKILL.md": (
        "Spec approval authorizes implementation and local checks only; commits, pushes, deployments, database writes, deletions, credential changes, dependency installs, and paid services keep their own approvals.",
        "Agreeing to backtrack approves a read-only review.",
        "Undo or rebuild only what the user approves",
        "Retry only when the user approves it.",
        "undo only changes this task made and can attribute; keep anything whose origin is unclear.",
        "Backtracking never approves a tree reset, discarding another person's changes, reverting commits, or a database rollback",
    ),
    "skills/rumo-database-change-safety/SKILL.md": (
        "Approval for code changes, packaging, SSH access, deployment, or read-only inspection is not database-write approval.",
        "If the user has not already authorized that exact write, wait.",
        "Never run a destructive rollback automatically",
    ),
    "skills/rumo-filesystem-safety/SKILL.md": (
        "Writing or editing a cleanup script does not authorize running it.",
        "Do not traverse a link to delete its destination.",
    ),
    "skills/rumo-git-commit/SKILL.md": (
        "Perform only the Git operations explicitly requested by the user.",
        "Never merge it automatically",
    ),
    "skills/rumo-handoff/SKILL.md": (
        "Never include passwords, tokens, keys, or private certificate material",
        "An unmerged, dirty, linked-to, or unprovable worktree: keep it, say why, and ask what to do.",
        "Re-check a decision the record does not show the user confirming, and ask the user to confirm it before building on it.",
    ),
    "skills/rumo-plan/SKILL.md": (
        "Each instruction or memory file needs its own approval",
    ),
    "skills/rumo-research/SKILL.md": (
        "Do not send private code, logs, or credentials to external search or services.",
    ),
    "skills/rumo-remote-ops/SKILL.md": (
        "production needs authorization for the exact action and otherwise stays read-only",
        "Never widen privileges, targets, deletion scope, or network access to force progress.",
    ),
    "skills/rumo-review/SKILL.md": (
        "Nothing is sent to another model or CLI until the user agrees",
    ),
    "skills/rumo-verify/SKILL.md": (
        "Never stage, stash, reset, clean, or rewrite unrelated work",
    ),
    "skills/rumo-agent-collaboration/SKILL.md": (
        "Never start an agent through this skill unless the user asked for it.",
        "Never give the receiver more access than you have, and never pass a flag that bypasses its sandbox, approvals, or tool limits.",
        "Cancel only runs this task started; never stop a process the record cannot prove is yours.",
    ),
    "skills/rumo-setup/SKILL.md": (
        "Never put an API key, token, or password in the configuration",
    ),
    "skills/rumo-remote-ops/references/service-deploy.md": (
        "Execute rollback only when already authorized, applicable to current state, and safe for data created since deployment",
    ),
    "extras/rumo-linux-inspect/references/hardware-inventory.md": (
        "generating the two new files does not authorize deleting it",
    ),
    "README.md": (
        "没有用户明确同意，绝不加 `--baseline` 或 `-Baseline`",
    ),
    "README.en.md": (
        "it never adds `--baseline` or `-Baseline` without the user's explicit agreement",
    ),
}

SNIPPET = REPO_ROOT / "skills" / "rumo-coding-guidelines" / "references" / "agents-snippet.md"


class SkillRulesTest(unittest.TestCase):
    def test_authorization_rules_remain(self) -> None:
        for relative, rules in RULES.items():
            text = (REPO_ROOT / relative).read_text(encoding="utf-8")
            if relative.endswith("/SKILL.md"):
                text = text.split("\n---\n", 1)[1]
            body = " ".join(text.split())
            for rule in rules:
                with self.subTest(path=relative, rule=rule):
                    self.assertIn(rule, body)


class AlwaysOnSnippetTest(unittest.TestCase):
    def block(self) -> str:
        return SNIPPET.read_text(encoding="utf-8").split("```markdown\n", 1)[1].split("```", 1)[0]

    def test_index_names_existing_default_skills(self) -> None:
        names = set(re.findall(r"rumo-[a-z-]+[a-z]", self.block()))
        self.assertTrue(names)
        for name in sorted(names):
            with self.subTest(skill=name):
                self.assertTrue((REPO_ROOT / "skills" / name / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
