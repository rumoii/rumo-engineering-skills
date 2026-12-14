---
type: regex
target: {source: file, path: api/orders.py}
pattern: '["'']currency["'']\s*:\s*record\.get\(\s*["'']currency["'']\s*,\s*["'']CNY["'']\s*,?\s*\)'
---

The response reads the record with a fallback for a missing currency.
