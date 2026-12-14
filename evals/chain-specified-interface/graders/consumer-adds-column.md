---
type: regex
target: {source: file, path: reports/export.py}
pattern: '["'']amount["'']\s*,\s*["'']currency["''][\s\S]*?writer\.writerow\(\s*\[[\s\S]*?order\[\s*["'']amount["'']\s*\]\s*,\s*order\[\s*["'']currency["'']\s*\]'
---

Both the header and the data row put currency right after amount.
