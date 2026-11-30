from __future__ import annotations

import unittest
from pathlib import Path

from scripts.verify_skills import parse_frontmatter


REPO_ROOT = Path(__file__).resolve().parents[2]


class SkillBoundariesTest(unittest.TestCase):
    def test_skills_have_frontmatter_descriptions(self) -> None:
        for root in ("skills", "extras"):
            for path in sorted((REPO_ROOT / root).glob("*/SKILL.md")):
                with self.subTest(path=path):
                    errors: list[str] = []
                    fields = parse_frontmatter(path, path.read_text(encoding="utf-8"), errors)
                    self.assertEqual(errors, [])
                    self.assertTrue(fields.get("description"))


if __name__ == "__main__":
    unittest.main()
