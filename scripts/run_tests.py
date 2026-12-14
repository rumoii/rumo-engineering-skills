#!/usr/bin/env python3
"""Run repository tests without inheriting user homes or Git configuration."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


REPO_ROOT = Path(__file__).resolve().parent.parent
CLIENT_HOME_VARS = {"CODEX_HOME", "CLAUDE_HOME", "CLAUDE_CONFIG_DIR", "AGENTS_HOME"}


def create_test_root(env: dict[str, str]) -> tempfile.TemporaryDirectory:
    git = shutil.which("git", path=env["PATH"])
    if git is None:
        raise RuntimeError("Git is required to verify the test temporary directory.")
    candidates = [os.environ.get(key) for key in ("TMPDIR", "TEMP", "TMP")]
    if os.name == "nt":
        for key in ("LOCALAPPDATA", "SystemRoot"):
            if key in os.environ:
                candidates.append(str(Path(os.environ[key]) / "Temp"))
    else:
        candidates.extend(("/tmp", "/var/tmp"))

    probe_env = {**env, "LC_ALL": "C", "GIT_DISCOVERY_ACROSS_FILESYSTEM": "1"}
    for candidate in dict.fromkeys(candidates):
        if not candidate:
            continue
        parent = Path(candidate).resolve()
        if not parent.is_dir():
            continue
        result = subprocess.run(
            [git, "-C", str(parent), "rev-parse", "--git-dir"],
            env=probe_env, capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 128 or "not a git repository (or any of the parent directories)" not in result.stderr:
            continue
        try:
            return tempfile.TemporaryDirectory(prefix="rumo-tests-", dir=parent)
        except OSError:
            continue
    raise RuntimeError("No writable test temporary directory outside a Git repository was found.")


@contextmanager
def isolated_test_environment():
    env = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith(("GIT_", "RUMO_")) and key.upper() not in CLIENT_HOME_VARS
    }
    # Keep tool directories from PATH, including PowerShell, Git Bash and Node.js.
    env["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", os.defpath)))
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
    with create_test_root(env) as directory:
        root = Path(directory)
        home = root / "home"
        temporary = root / "tmp"
        home.mkdir()
        temporary.mkdir()
        config = root / "gitconfig"
        config.touch()
        env.update(
            HOME=str(home), USERPROFILE=str(home),
            TMPDIR=str(temporary), TEMP=str(temporary), TMP=str(temporary),
            GIT_CONFIG_GLOBAL=str(config),
        )
        yield env


def main() -> int:
    arguments = sys.argv[1:] or ["discover", "-s", "scripts/tests", "-p", "test_*.py"]
    try:
        with isolated_test_environment() as env:
            return subprocess.run([sys.executable, "-m", "unittest", *arguments], cwd=REPO_ROOT, env=env).returncode
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Test environment setup failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
