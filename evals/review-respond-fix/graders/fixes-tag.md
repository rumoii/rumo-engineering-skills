---
type: regex
target: {source: file, path: tags.py}
pattern: 'return\s+tag\.(?:strip\(\)\.lower|lower\(\)\.strip)\(\)'
---

The return expression trims the tag and keeps lowercase normalization.
