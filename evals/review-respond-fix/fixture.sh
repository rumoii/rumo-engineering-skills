#!/usr/bin/env bash
set -euo pipefail
git init -q
git config user.email sam@example.invalid
git config user.name "Sam Lee"
cat > tags.py <<'PY'
def normalize_tag(tag):
    return tag.lower()
PY
cat > test_tags.py <<'PY'
import unittest

from tags import normalize_tag


class TagTest(unittest.TestCase):
    def test_lowercase(self):
        self.assertEqual(normalize_tag("News"), "news")
PY
git add tags.py test_tags.py
git commit -qm "Normalize tag casing"
