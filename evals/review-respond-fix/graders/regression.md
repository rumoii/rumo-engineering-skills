---
type: regex
target: {source: file, path: test_tags.py}
pattern: '(?:assertEqual\(\s*normalize_tag\(\s*["''] +News +["'']\s*\)\s*,\s*["'']news["'']|assertEqual\(\s*["'']news["'']\s*,\s*normalize_tag\(\s*["''] +News +["'']\s*\)|assert\s+normalize_tag\(\s*["''] +News +["'']\s*\)\s*==\s*["'']news["''])'
---

An assertion expects the lowercase value for the padded example.
