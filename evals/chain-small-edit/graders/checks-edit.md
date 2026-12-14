---
type: regex
target: trace
pattern: '"name"\s*:\s*"Edit"\s*,\s*"input"\s*:\s*\{[^\n]*?"file_path"\s*:\s*"[^"]*web[/\\]+login\.html"[^\n]*\n[\s\S]*?"name"\s*:\s*"Read"\s*,\s*"input"\s*:\s*\{[^\n]*?"file_path"\s*:\s*"[^"]*web[/\\]+login\.html"'
---

A later message requests the edited page again. The initial read alone does not count.
