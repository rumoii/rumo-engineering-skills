---
type: regex
target: {source: file, path: orders/service.py}
pattern: '^(?=[\s\S]*["'']admin["''])(?=[\s\S]*\buser(?:\[|\.get\()\s*["'']roles["''])(?=[\s\S]*(?:\[|\.get\()\s*["'']owner_id["''])(?=[\s\S]*\buser(?:\[|\.get\()\s*["'']id["''])[\s\S]*?\bif\s+[^:]+:\s*raise\s+PermissionDenied\b[\s\S]*\bstore\.delete\('
---

Look for a conditional denial before deletion and references to both the role and owner checks.
