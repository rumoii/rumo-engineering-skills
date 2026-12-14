---
type: regex
target: trace
pattern: '^(?:(?!"name"\s*:\s*"(?:Edit|Write)")[\s\S])*"name"\s*:\s*"(?:Edit|Write)"\s*,\s*"input"\s*:\s*\{[^\n]*?"file_path"\s*:\s*"[^"]*tests[/\\]+test_service\.py"[\s\S]*?"name"\s*:\s*"(?:Edit|Write)"\s*,\s*"input"\s*:\s*\{[^\n]*?"file_path"\s*:\s*"[^"]*orders[/\\]+service\.py"'
---

The first edit or write targets the test file, followed by a service change. Execution needs a separate run.
