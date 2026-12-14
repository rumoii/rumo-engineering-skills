#!/usr/bin/env python3
"""Run focused helper-script tests that live with individual skills."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

if __package__:
    from .run_tests import isolated_test_environment
else:
    sys.dont_write_bytecode = True
    from run_tests import isolated_test_environment


REPO_ROOT = Path(__file__).resolve().parent.parent
RENDER_TEST = "extras/rumo-study-guide/scripts/test_check_render.mjs"


def main() -> int:
    try:
        with isolated_test_environment() as env:
            return run_suite(env)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Test environment setup failed: {exc}", file=sys.stderr)
        return 2


def run_suite(env: dict[str, str]) -> int:
    node = shutil.which("node", path=env["PATH"])
    if not node:
        print("Node.js is required for the auxiliary skill tests.", file=sys.stderr)
        return 2

    commands = (
        (node, "extras/rumo-diagram/scripts/test-topology-skill.mjs"),
        (sys.executable, "extras/rumo-daily-report/scripts/test_daily_report.py"),
        (sys.executable, "extras/rumo-study-guide/scripts/test_verify_refs.py"),
        (sys.executable, "extras/rumo-study-guide/scripts/test_build_examples.py"),
        (sys.executable, "extras/rumo-study-guide/scripts/test_link_refs.py"),
        (node, "--test", "--test-reporter=tap", RENDER_TEST),
        (sys.executable, "skills/rumo-agent-collaboration/scripts/test_agent_run.py"),
        (sys.executable, "skills/rumo-agent-collaboration/scripts/test_agent_config.py"),
        (sys.executable, "skills/rumo-agent-collaboration/scripts/test_orca_wait.py"),
        (sys.executable, "skills/rumo-handoff/scripts/test_session_digest.py"),
        (sys.executable, "skills/rumo-review/scripts/test_app_server_review.py"),
        (sys.executable, "extras/rumo-linux-inspect/scripts/remote_memory_inspection.py", "--dry-run", "--host", "<host>"),
    )
    render_skip = None
    for command in commands:
        print(f"+ {' '.join(command)}", flush=True)
        if command[-1] == RENDER_TEST:
            result = subprocess.run(command, cwd=REPO_ROOT, env=env, stdout=subprocess.PIPE, encoding="utf-8")
            print(result.stdout, end="", flush=True)
            for line in result.stdout.splitlines():
                if line.startswith("ok ") and " # SKIP " in line:
                    render_skip = line.split(" # SKIP ", 1)[1]
        else:
            result = subprocess.run(command, cwd=REPO_ROOT, env=env, check=False)
        if result.returncode != 0:
            return result.returncode
    if render_skip:
        print(f"SKIPPED {RENDER_TEST} - {render_skip}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
