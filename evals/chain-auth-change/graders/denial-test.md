---
type: regex
target: {source: file, path: tests/test_service.py}
pattern: '(?:assertRaises|raises)\(\s*PermissionDenied(?:\s*,\s*delete_order\b|\s*\)\s*:\s*delete_order\s*\()'
---

The tests cover the denied path, not only the allowed one.
