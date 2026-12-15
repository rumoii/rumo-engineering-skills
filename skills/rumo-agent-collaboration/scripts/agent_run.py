#!/usr/bin/env python3
"""Run another agent CLI for one non-interactive turn, record it, and resume it by session ID.

Each CLI is described by an adapter file (JSON): the bundled ones live in
../adapters/, and user adapters in $RUMO_AGENT_ADAPTERS_DIR, else
<runs-dir>/adapters/, where a user adapter replaces a bundled one of the same
name. Subcommands: list, show, check, start, resume, status, cancel, record,
watch, wait, runs, and open (an interactive CLI in a window the user can see).

Each run lives in <runs-dir>/<run-id>/ with meta.json and one folder per turn.
The prompt travels on stdin or in a file the adapter names, never on the
command line. The caller picks read-only, workspace-write, or native-write;
an adapter that offers a level maps it to that CLI's own limits, and adapters
that contain sandbox- or approval-bypassing flags are refused.

Exit codes: 0 turn finished with a final reply; 1 the turn failed or produced
no reply; 2 refused (usage, missing CLI, adapter, level or flag, run busy or
unreconciled); 3 the turn hit the timeout and was stopped. With --detach,
start and resume return once the turn is launched (exit 0) and a detached
recorder finishes it; `watch` follows the turn and exits with the turn's code.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ACCESS_LEVELS = ("read-only", "workspace-write", "native-write")
RUNNING = ("launched", "session-known", "cancelling", "interactive")
TERMINAL = ("exited", "failed", "launch-failed", "timed-out", "cancelled", "abandoned", "interrupted", "closed")
RUNS_DIR_ENV = "RUMO_AGENT_RUNS_DIR"
ADAPTERS_DIR_ENV = "RUMO_AGENT_ADAPTERS_DIR"
BUNDLED_ADAPTERS = Path(__file__).resolve().parent.parent / "adapters"
PLACEHOLDERS = {"{access}", "{session}", "{model}", "{effort}", "{prompt_file}", "{cwd}"}
# Only interactive_start may use these: {opening} is the script's one-line pointer to the brief file.
INTERACTIVE_PLACEHOLDERS = {"{opening}", "{run_name}"}
WINDOW_GROUP = "rumo-agents"
# How long a detached start waits for the turn to launch, and how long watch tolerates a running
# record whose process is gone before reporting it unreconciled.
DETACH_WAIT = 60
WATCH_GRACE = 60
# How long a CLI may keep running after the event its adapter declares as `output.end` before it is stopped.
END_GRACE = 30
PROGRESS_WIDTH = 300
# Substrings that mark a flag or setting which bypasses a CLI's sandbox, approvals, or tool limits.
FORBIDDEN = ("dangerous", "bypass", "yolo", "danger-full", "skip-permission", "skip_permissions", "--force", "auto-approve", "always-approve", "approve-mcps", "--allow-all", "--no-sandbox")


class Refused(Exception):
    """The requested operation cannot safely continue."""


# --- Adapters ---------------------------------------------------------------

def adapter_dirs(runs_dir: str | None) -> list[tuple[str, Path]]:
    user = Path(os.environ[ADAPTERS_DIR_ENV]) if os.environ.get(ADAPTERS_DIR_ENV) else runs_root(runs_dir) / "adapters"
    return [("bundled", BUNDLED_ADAPTERS), ("user", user)]


def forbidden_values(value: object) -> list[str]:
    """Scan templates and JSON-encoded settings, including escaped JSON strings."""
    if isinstance(value, dict):
        found = [word for item in (*value.keys(), *value.values()) for word in forbidden_values(item)]
        for key, setting in value.items():
            key = re.sub(r"[^a-z]", "", str(key).lower())
            if any(key.endswith(suffix) for suffix in ("allowall", "autoapprove", "skippermissions", "disablesandbox")) and str(setting).strip().lower() in ("true", "1", "yes", "on", "y"):
                found.append("automatic approval setting")
        return found
    if isinstance(value, list):
        found = [word for item in value for word in forbidden_values(item)]
        for index, token in enumerate(value):
            if isinstance(token, str) and token.lower().split("=", 1)[0] in ("-y", "-f", "--yes", "--yes-always"):
                found.append("automatic approval alias")
            if isinstance(token, str) and token.lower() == "--sandbox" and index + 1 < len(value) and str(value[index + 1]).lower() in ("false", "off", "disabled", "none"):
                found.append("disabled sandbox")
            if isinstance(token, str) and token.lower() in ("--sandbox=false", "--sandbox=off", "--sandbox=disabled", "--sandbox=none"):
                found.append("disabled sandbox")
        return found
    if not isinstance(value, str):
        return []
    found = [word for word in FORBIDDEN if word in value.lower()]
    try:
        decoded = json.loads(value)
    except (ValueError, RecursionError):
        return found
    if decoded != value:
        found += forbidden_values(decoded)
    return found


def string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(t, str) and "\0" not in t for t in value)


def valid_rule(rule: object) -> bool:
    if not isinstance(rule, dict):
        return False
    fields = rule.get("field")
    fields = fields if isinstance(fields, list) else [fields]
    match = rule.get("match", {})
    return bool(fields) and all(isinstance(f, str) and all(f.split(".")) for f in fields) and (
        isinstance(match, dict) and all(isinstance(k, str) and all(k.split(".")) for k in match)
        and rule.get("pick", "last") in ("last", "join")
        and rule.get("transform", "text_parts") == "text_parts"
    )


def models_problems(models: object) -> list[str]:
    """A models entry is a fixed alias list, or a listing command whose JSON or text output names the models."""
    if not isinstance(models, dict):
        return ["must be an object"]
    if "static" in models:
        ok = isinstance(models["static"], list) and models["static"] and all(isinstance(m, str) and m.strip() for m in models["static"])
        return [] if ok and set(models) <= {"static", "note"} else ["static must be a nonempty list of model names, with an optional note"]
    args = models.get("args")
    if not string_list(args) or any(t.startswith("{") for t in args or []):
        return ["args must be literal argv tokens"]
    if models.get("format") == "json":
        allowed = {"args", "format", "items", "id", "efforts", "default_effort", "skip", "note"}
        fields = [models.get("items"), models.get("id")]
        efforts = models.get("efforts")
        if efforts is not None:
            fields += [efforts.get("list"), efforts.get("field")] if isinstance(efforts, dict) else [None]
        if not all(isinstance(f, str) and all(f.split(".")) for f in fields) or set(models) - allowed:
            return ["json format needs dotted items and id paths, optional efforts {list, field}, default_effort, and skip"]
        if not isinstance(models.get("skip", {}), dict):
            return ["skip must map dotted paths to values"]
        return []
    if models.get("format") == "text":
        try:
            pattern = re.compile(models.get("pattern", ""))
        except (re.error, TypeError):
            return ["text format needs a valid pattern"]
        template = models.get("id", "{id}")
        names = set(re.findall(r"\{(\w+)\}", template)) if isinstance(template, str) else {None}
        if not names or not names <= set(pattern.groupindex) or set(models) - {"args", "format", "pattern", "id", "note"}:
            return ["text format needs a pattern whose named groups fill the id template"]
        return []
    return ["format must be json or text, or use static"]


def validate_adapter(adapter: object) -> list[str]:
    """Validate the declaration; this does not sandbox an arbitrary executable."""
    if not isinstance(adapter, dict):
        return ["adapter must be a JSON object"]
    problems = []
    for key in ("name", "executable", "help", "prompt", "access", "start", "session", "output"):
        if key not in adapter:
            problems.append(f"missing {key}")
    if problems:
        return problems
    if "disabled_reason" in adapter and (not isinstance(adapter["disabled_reason"], str)
            or not adapter["disabled_reason"].strip() or "\0" in adapter["disabled_reason"]):
        problems.append("disabled_reason must be a nonempty string without NUL")
    if "resume_contract" in adapter and (not isinstance(adapter["resume_contract"], str)
            or not adapter["resume_contract"].strip() or "\0" in adapter["resume_contract"]):
        problems.append("resume_contract must be a nonempty string without NUL")
    if "refuse_if_exists" in adapter and (not string_list(adapter["refuse_if_exists"])
            or any(not path.strip() for path in adapter["refuse_if_exists"])):
        problems.append("refuse_if_exists must be a list of nonempty strings without NUL")
    if not isinstance(adapter["name"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", adapter["name"]):
        problems.append("name must be lowercase letters, digits, or hyphens")
    if not isinstance(adapter["executable"], str) or not adapter["executable"] or any(c in adapter["executable"] for c in "\0\r\n"):
        problems.append("executable must be a nonempty program name or path")
    if adapter["prompt"] not in ("stdin", "file"):
        problems.append("prompt must be stdin or file; a prompt on the command line is not allowed")
    access = adapter["access"]
    if not isinstance(access, dict) or "read-only" not in access:
        problems.append("access must define read-only")
    elif set(access) - set(ACCESS_LEVELS):
        problems.append(f"unknown access levels: {sorted(set(access) - set(ACCESS_LEVELS))}")
    session, output = adapter["session"], adapter["output"]
    if not isinstance(session, dict) or not isinstance(output, dict):
        return problems + ["session and output must be objects"]
    source = session.get("source")
    if source not in ("preassign", "event", "none"):
        problems.append("session.source must be preassign, event, or none")
    if source != "none" and "resume" not in adapter:
        problems.append("resume is required unless session.source is none")
    if source == "event" and not valid_rule(session):
        problems.append("session event rule is invalid")
    if output.get("format") not in ("jsonl", "text"):
        problems.append("output.format must be jsonl or text")
    if output.get("format") == "text" and source == "event":
        problems.append("event sessions require jsonl output")
    if output.get("format") == "jsonl" and not valid_rule(output.get("final")):
        problems.append("output.final must be an extraction rule for jsonl")
    errors = output.get("error", [])
    errors = errors if isinstance(errors, list) else [errors]
    if not all(valid_rule(rule) for rule in errors):
        problems.append("output.error rules are invalid")
    end = output.get("end")
    if end is not None and not (
        isinstance(end, dict) and isinstance(end.get("match"), dict) and end["match"]
        and all(isinstance(k, str) and all(k.split(".")) for k in end["match"])
    ):
        problems.append("output.end must be a nonempty match rule")
    progress = adapter.get("progress", [])
    if not isinstance(progress, list) or not all(
        valid_rule(rule) and isinstance(rule.get("label"), str) and rule["label"].strip()
        and (rule.get("label_field") is None or isinstance(rule["label_field"], str) and all(rule["label_field"].split(".")))
        for rule in progress
    ):
        problems.append("progress must be a list of extraction rules, each with a label")
    verified = adapter.get("verified")
    if verified is not None and (not isinstance(verified, dict) or not all(
        isinstance(verified.get(k), str) and verified[k] for k in ("version", "on")
    ) or not isinstance(verified.get("live_run"), bool)):
        problems.append("verified must be null or contain version, on, and boolean live_run")

    argv_parts = [
        adapter["start"], adapter.get("resume", []), adapter.get("model", []), adapter.get("effort", []), adapter.get("interactive", []),
    ]
    resume_access = adapter.get("resume_access", {})
    if not isinstance(resume_access, dict) or (resume_access and isinstance(access, dict) and set(resume_access) != set(access)):
        problems.append("resume_access must cover the same levels as access")
    for table in (access, resume_access):
        if isinstance(table, dict):
            argv_parts += list(table.values())
    for part in argv_parts:
        if not string_list(part):
            problems.append("argv templates must be lists of strings")
            continue
        for token in part:
            unknown = set(re.findall(r"\{[^{}]*\}", token)) - PLACEHOLDERS
            if unknown:
                problems.append(f"unknown placeholder {sorted(unknown)} in {token!r}")
            if "{access}" in token and token != "{access}":
                problems.append("{access} must occupy a whole argv token")
    for kind in ("start", "resume"):
        if kind not in adapter or not string_list(adapter[kind]):
            continue
        if "{access}" not in adapter[kind]:
            problems.append(f"{kind} must include {{access}}")
        for name in ("model", "effort"):
            if any(f"{{{name}}}" in t and t != f"{{{name}}}" for t in adapter[kind]):
                problems.append(f"{kind} must use {{{name}}} as a whole token for optional {name} flags")
        if (source == "preassign" or kind == "resume" and source == "event") and not any("{session}" in t for t in adapter[kind]):
            problems.append(f"{kind} must pass {{session}} for this session source")
    if string_list(adapter.get("model", [])) and any(
        placeholder != "{model}" for token in adapter.get("model", []) for placeholder in re.findall(r"\{[^{}]*\}", token)
    ):
        problems.append("model flags may substitute only {model}")
    effort_flags, efforts = adapter.get("effort", []), adapter.get("efforts")
    if string_list(effort_flags) and any(
        placeholder != "{effort}" for token in effort_flags for placeholder in re.findall(r"\{[^{}]*\}", token)
    ):
        problems.append("effort flags may substitute only {effort}")
    if effort_flags and not (isinstance(efforts, list) and efforts and all(
        isinstance(e, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]*", e) for e in efforts
    )):
        problems.append("effort flags need efforts: a nonempty list of lowercase level names")
    if efforts is not None and not effort_flags:
        problems.append("efforts requires effort flags")
    models = adapter.get("models")
    if models is not None:
        problems += [f"models: {p}" for p in models_problems(models)]
        if isinstance(models, dict) and string_list(models.get("args")):
            argv_parts.append(models["args"])
    for table in (access, resume_access):
        if isinstance(table, dict) and any("{" in t or "}" in t for p in table.values() if string_list(p) for t in p):
            problems.append("access flags must be literal tokens")
    envs = [adapter.get("env", {})]
    access_env = adapter.get("access_env", {})
    if not isinstance(access_env, dict) or (isinstance(access, dict) and set(access_env) - set(access)):
        problems.append("access_env must map offered access levels to environments")
    elif isinstance(access_env, dict):
        envs += list(access_env.values())
    for env in envs:
        if not isinstance(env, dict) or not all(
            isinstance(k, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k)
            and isinstance(v, str) and "\0" not in v for k, v in env.items()
        ):
            problems.append("env and access_env entries must map environment names to strings")
    help_items = adapter["help"]
    if not isinstance(help_items, list) or not help_items:
        problems.append("help must be a nonempty list")
        help_items = []
    for item in help_items:
        if not isinstance(item, dict) or not string_list(item.get("args")) or not string_list(item.get("flags")):
            problems.append("each help entry needs args and flags lists")
            continue
        args = item["args"]
        if not args or args[-1] != "--help" or any(not re.fullmatch(r"[a-z0-9][a-z0-9-]*", t) for t in args[:-1]):
            problems.append("help args must be literal subcommands followed by --help")
        argv_parts.append(args)
    interactive_start = adapter.get("interactive_start")
    if interactive_start is not None:
        if not string_list(interactive_start):
            problems.append("interactive_start must be a list of strings")
            interactive_start = []
        for token in interactive_start:
            unknown = set(re.findall(r"\{[^{}]*\}", token)) - PLACEHOLDERS - INTERACTIVE_PLACEHOLDERS
            if unknown:
                problems.append(f"unknown placeholder {sorted(unknown)} in {token!r}")
            for placeholder in ("{access}", "{model}", "{effort}", *INTERACTIVE_PLACEHOLDERS):
                if placeholder in token and token != placeholder:
                    problems.append(f"{placeholder} must occupy a whole argv token in interactive_start")
        if interactive_start and not {"{access}", "{opening}", "{session}"} <= set(interactive_start):
            problems.append("interactive_start must include {access}, {session}, and {opening}")
        if interactive_start and source != "preassign":
            # The report is read back by resuming the same session headlessly after the window closes.
            problems.append("interactive_start requires a preassigned session")
    for word in sorted(set(forbidden_values([argv_parts, envs, interactive_start or []]))):
        problems.append(f"contains a sandbox or approval bypass ({word!r})")
    if adapter["prompt"] == "file":
        for name in ("start", "resume"):
            if name in adapter and string_list(adapter[name]) and not any("{prompt_file}" in t for t in adapter[name]):
                problems.append(f"{name} must pass {{prompt_file}} when prompt is file")
    return problems


def load_adapters(runs_dir: str | None) -> dict[str, dict]:
    """Every adapter by name, later sources replacing earlier ones; invalid ones carry their problems."""
    found: dict[str, dict] = {}
    for source, directory in adapter_dirs(runs_dir):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                adapter = json.loads(path.read_text(encoding="utf-8"))
                problems = validate_adapter(adapter)
            except (ValueError, OSError, RecursionError) as exc:
                adapter, problems = {}, [f"invalid JSON: {exc}"]
            name = adapter.get("name") if isinstance(adapter, dict) else None
            name = name if isinstance(name, str) and name else path.stem
            if not isinstance(adapter, dict):
                adapter = {}
            found[name] = {
                "adapter": adapter, "problems": problems, "source": source, "path": str(path),
                "overrides_bundled": source == "user" and found.get(name, {}).get("source") == "bundled",
            }
    return found


def disabled_reason(adapter: dict) -> str | None:
    if "disabled_reason" in adapter:
        reason = adapter["disabled_reason"]
        return reason.strip() if isinstance(reason, str) and reason.strip() and "\0" not in reason else "invalid disabled_reason"
    paths = adapter.get("refuse_if_exists", [])
    if not string_list(paths) or any(not path.strip() for path in paths):
        return "invalid refuse_if_exists"
    for template in paths:
        names = re.findall(r"\{env:([^{}]+)\}", template)
        if any(name not in os.environ for name in names):
            continue
        expanded = re.sub(r"\{env:([^{}]+)\}", lambda match: os.environ[match[1]], template)
        if Path(expanded).exists():
            return f"refuse_if_exists path exists: {expanded}"
    return None


def workspace_resume_settings(adapter: dict) -> tuple:
    access = "workspace-write"
    return (
        adapter["access"][access],
        (adapter.get("resume_access") or adapter["access"])[access],
        adapter.get("resume"),
        adapter.get("interactive"),
        {**adapter.get("env", {}), **adapter.get("access_env", {}).get(access, {})},
    )


def run_disabled_reason(meta: dict, run_dir: Path) -> str | None:
    # Current safety requirements can refuse a saved snapshot, but never replace its argv or permissions.
    saved = meta["adapter"]
    current = load_adapters(str(run_dir.parent)).get(meta["cli"])
    adapter = current["adapter"] if current else {}
    reason = disabled_reason(saved) or disabled_reason(adapter)
    if reason:
        return reason
    contract = adapter.get("resume_contract")
    access = meta["access"]
    usable = bool(current and not current["problems"])
    if saved.get("resume_contract") != contract:
        reason = "resume_contract differs from the current adapter"
    elif usable and access not in adapter["access"]:
        reason = f"the current adapter no longer offers {access}"
    elif access == "workspace-write":
        if not usable:
            reason = "no usable current adapter can confirm workspace-write"
        elif not contract and (validate_adapter(saved) or access not in saved["access"]
                               or workspace_resume_settings(saved) != workspace_resume_settings(adapter)):
            reason = "workspace-write resume settings differ from the current adapter"
    if reason:
        return (f"{reason}. Start a new run with "
                f"agent_run.py start {meta['cli']} --cwd <dir> --prompt-file <brief> --access read-only")
    return None


def get_adapter(name: str, runs_dir: str | None, *, allow_disabled: bool = False) -> dict:
    entry = load_adapters(runs_dir).get(name)
    if entry is None:
        raise Refused(f"no adapter named {name!r}; see references/adapters.md to add one")
    if entry["problems"]:
        raise Refused(f"adapter {entry['path']} is unusable: {'; '.join(entry['problems'])}")
    if not allow_disabled and (reason := disabled_reason(entry["adapter"])):
        raise Refused(f"adapter {name!r} is disabled: {reason}")
    return entry


def render(adapter: dict, kind: str, access: str, cwd: str, model: str | None, session: str | None, prompt_file: str | None,
           opening: str | None = None, run_name: str | None = None, effort: str | None = None) -> list[str]:
    """Expand an argv template; {access}, {model}, and {effort} expand to whole token lists."""
    if access not in adapter["access"]:
        offered = ", ".join(adapter["access"])
        raise Refused(f"{adapter['name']} does not offer {access}; it offers {offered}")
    if kind == "resume" and adapter.get("resume_access"):
        access_tokens = adapter["resume_access"][access]
    else:
        access_tokens = adapter["access"][access]
    for name, value in (("model", model), ("session", session)):
        if value is not None and (not isinstance(value, str) or not value.strip() or value.startswith("-") or any(c in value for c in '\0\r\n"&|^%!')):
            raise Refused(f"{name} must be a nonempty identifier, not an option")
    if effort is not None and effort not in (adapter.get("efforts") or []):
        offered = ", ".join(adapter.get("efforts") or []) or "no effort setting"
        raise Refused(f"{adapter['name']} does not offer effort {effort!r}; it offers {offered}")
    values = {"{session}": session or "", "{cwd}": cwd, "{prompt_file}": prompt_file or "", "{model}": model or "", "{run_name}": run_name or ""}
    argv: list[str] = []
    for token in adapter[kind]:
        if token == "{access}":
            argv += access_tokens
        elif token == "{model}":
            argv += [t.replace("{model}", model) for t in adapter.get("model", [])] if model else []
        elif token == "{effort}":
            argv += [t.replace("{effort}", effort) for t in adapter.get("effort", [])] if effort else []
        elif token == "{opening}":
            argv.append(opening or "")
        else:
            argv.append(re.sub(r"\{(?:session|cwd|prompt_file|model|run_name)\}", lambda m: values[m[0]], token))
    # Paths and model IDs are data: do not reject innocent words inside them as bypass flags.
    if any("\0" in t for t in argv):
        raise Refused("argv contains a NUL character")
    if any(forbidden_values(argv[i:i + 2] if t.lower() == "--sandbox" else [t]) for i, t in enumerate(argv) if t.startswith("-")):
        raise Refused("rendered argv contains a sandbox or approval bypass")
    return argv


def cli_environment(overrides: dict[str, str] | None = None) -> dict[str, str]:
    env = {**os.environ, **(overrides or {})}
    env.pop("STARLING_TOOL_TOKEN", None)
    return env


def child_environment(adapter: dict, access: str, cwd: str) -> dict[str, str]:
    overrides = {**adapter.get("env", {}), **adapter.get("access_env", {}).get(access, {})}
    if os.name == "nt":
        overrides = {key.upper(): value for key, value in overrides.items()}
    # Some CLIs, such as OpenCode, take their project directory from PWD rather than the process directory.
    return cli_environment({**overrides, "PWD": cwd})


# --- Output parsing ---------------------------------------------------------

def dig(event: object, path: str) -> object:
    for key in path.split("."):
        if not isinstance(event, dict) or key not in event:
            return None
        event = event[key]
    return event


def text_of(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        if all(isinstance(v, str) for v in value):
            return "\n".join(value)
        return "".join(p["text"] for p in value if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str))
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False)


def matches(event: dict, rule: dict) -> bool:
    return all(dig(event, path) == expected for path, expected in rule.get("match", {}).items())


def field_text(event: dict, rule: dict) -> str | None:
    """Text of the first candidate `field` that is present and nonblank."""
    for field in rule["field"] if isinstance(rule["field"], list) else [rule["field"]]:
        value = dig(event, field)
        if value not in (None, "", []):
            text = text_of(value)
            if text.strip():
                return text
    return None


def extract(events: list[dict], rule: dict) -> str | None:
    """Values of `field` (first present candidate) from events matching every `match` path."""
    values = [v for v in (field_text(e, rule) for e in events if matches(e, rule)) if v]
    if not values:
        return None
    return "".join(values) if rule.get("pick") == "join" else values[-1]


def parse_output(adapter: dict, events: list[dict], stdout_text: str, preassigned: str | None) -> dict:
    output, session_rule = adapter["output"], adapter["session"]
    if output["format"] == "text":
        final = stdout_text.strip() or None
        return {"session": preassigned if final else None, "final": final, "error": None}
    session = preassigned if events and session_rule["source"] == "preassign" else None
    if session_rule["source"] == "event":
        session = extract(events, session_rule)
    rules = output.get("error") or []
    errors = [e for e in (extract(events, r) for r in (rules if isinstance(rules, list) else [rules])) if e]
    return {"session": session, "final": extract(events, output["final"]), "error": errors[-1] if errors else None}


def progress_lines(rules: list[dict], event: dict) -> list[str]:
    """One `[label] text` line per matching progress rule, collapsed to a single line."""
    lines = []
    for rule in rules:
        text = field_text(event, rule) if matches(event, rule) else None
        if text is None:
            continue
        label, name = rule["label"], dig(event, rule["label_field"]) if rule.get("label_field") else None
        if isinstance(name, str) and name.strip():
            label += " " + name.strip()
        text = " ".join(text.split())
        lines.append(f"[{label}] {text if len(text) <= PROGRESS_WIDTH else text[:PROGRESS_WIDTH - 1] + '…'}")
    return lines


# --- Records ----------------------------------------------------------------

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def runs_root(value: str | None) -> Path:
    root = Path(value or os.environ.get(RUNS_DIR_ENV) or Path.home() / ".rumo-agent-runs")
    return root.expanduser().resolve()


def private_mkdir(path: Path, exist_ok: bool = False) -> None:
    missing = []
    current = path
    while not current.exists():
        missing.append(current)
        current = current.parent
    path.mkdir(parents=True, mode=0o700, exist_ok=exist_ok)
    if os.name != "nt":
        for directory in missing:
            directory.chmod(0o700)


def private_open(path: Path, mode: str):
    return open(path, mode, opener=lambda target, flags: os.open(target, flags, 0o600))


def private_write(path: Path, data: bytes) -> None:
    with private_open(path, "wb") as handle:
        handle.write(data)


class RecordDiagnostics:
    """Track the lock and commit point for one record command."""

    def __init__(self) -> None:
        self.meta_replaced = False
        self.begin_lock()

    def begin_lock(self) -> None:
        self.requested = time.monotonic()
        self.acquired: float | None = None
        self.acquired_at: str | None = None
        self.released: float | None = None

    def report(self, operation: str, path: Path, error: OSError) -> None:
        acquired = self.acquired
        end = self.released if self.released is not None else time.monotonic()
        entry = {
            "operation": operation, "path": str(path), "winerror": getattr(error, "winerror", None),
            "errno": error.errno, "writer_pid": os.getpid(),
            "lock_acquired_at": self.acquired_at,
            "lock_wait_ms": round(((acquired if acquired is not None else end) - self.requested) * 1000, 3),
            "lock_held_ms": round((end - acquired) * 1000, 3) if acquired is not None else None,
            "lock_holder_pid": os.getpid() if acquired is not None and self.released is None else None,
            "meta_replaced": self.meta_replaced,
        }
        try:
            print("record I/O failure: " + json.dumps(entry), file=sys.stderr, flush=True)
        except OSError:
            pass  # A diagnostic must never replace the original I/O error.


@contextmanager
def record_io(operation: str, path: Path, diagnostics: RecordDiagnostics | None):
    try:
        yield
    except OSError as exc:
        if diagnostics is not None:
            diagnostics.report(operation, path, exc)
        raise


def write_json(path: Path, data: object, diagnostics: RecordDiagnostics | None = None) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        private_write(tmp, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        with record_io("os.replace", path, diagnostics):
            os.replace(tmp, path)
        if diagnostics is not None:
            diagnostics.meta_replaced = True
    finally:
        with record_io("unlink", tmp, diagnostics):
            tmp.unlink(missing_ok=True)


@contextmanager
def record_lock(run_dir: Path, diagnostics: RecordDiagnostics | None = None):
    """OS-owned lock: a crashed writer releases it without deleting a lock file."""
    if not (run_dir / "meta.json").is_file():
        raise Refused(f"no run record at {run_dir}")
    path = run_dir / ".lock"
    if diagnostics is not None:
        diagnostics.begin_lock()
    handle = private_open(path, "a+b")
    try:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        deadline = time.monotonic() + 45
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise Refused("run record is busy; inspect status before retrying")
                time.sleep(0.02)
        if diagnostics is not None:
            diagnostics.acquired = time.monotonic()
            diagnostics.acquired_at = now()
        try:
            yield
        finally:
            with record_io("unlock", path, diagnostics):
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            if diagnostics is not None:
                diagnostics.released = time.monotonic()
    finally:
        with record_io("close", path, diagnostics):
            handle.close()


def load_meta(run_dir: Path) -> dict:
    path = run_dir / "meta.json"
    if not path.is_file():
        raise Refused(f"no run record at {run_dir}")
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"cannot read run record at {run_dir}: {exc}") from exc
    if not isinstance(meta, dict) or not isinstance(meta.get("turns"), list):
        raise Refused(f"invalid run record at {run_dir}")
    return meta


def update_turn(run_dir: Path, number: int, **fields: object) -> dict:
    with record_lock(run_dir):
        meta = load_meta(run_dir)
        turn = meta["turns"][number - 1]
        if turn.get("state") in TERMINAL or (turn.get("state") == "cancelling" and fields.get("state") not in ("cancelled", "launched")):
            fields.pop("state", None)
        turn.update(fields)
        if fields.get("session_id") and number == len(meta["turns"]):
            meta["session_id"] = fields["session_id"]
        write_json(run_dir / "meta.json", meta)
        return meta


def read_events(path: Path) -> tuple[list[dict], int, str]:
    events, malformed = [], 0
    if not path.is_file():
        return events, malformed, ""
    text = path.read_bytes().decode("utf-8", errors="replace")
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            malformed += 1
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            malformed += 1
    return events, malformed, text


# --- Processes --------------------------------------------------------------

def is_batch_launcher(path: str) -> bool:
    return Path(path).suffix.lower() in (".cmd", ".bat")


def resolve_executable(adapter: dict, override: str | None) -> list[str]:
    if override:
        path = Path(override).resolve()
        if not path.is_file():
            raise Refused(f"executable not found: {override}")
        return [sys.executable, str(path)] if path.suffix.lower() == ".py" else [str(path)]
    name = adapter["executable"]
    found = shutil.which(name)
    if os.name == "nt" and found and is_batch_launcher(found):
        direct_name = Path(name).with_name(Path(found).with_suffix(".exe").name)
        direct = shutil.which(str(direct_name))
        if direct and Path(direct).suffix.lower() == ".exe":
            found = direct
    if not found:
        raise Refused(f"{name} is not installed or not on PATH")
    return [str(Path(found).resolve())]


def linux_process_identity(pid: int, proc_root: Path = Path("/proc")) -> tuple[str, str | None]:
    """Read kernel identity without inspecting arguments or environment."""
    try:
        boot = str(uuid.UUID((proc_root / "sys/kernel/random/boot_id").read_text(encoding="ascii").strip()))
    except (OSError, ValueError, UnicodeError):
        return "unknown", None
    try:
        stat = (proc_root / str(pid) / "stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError):
        return "gone", None
    except (OSError, UnicodeError):
        return "unknown", None
    try:
        # comm can contain spaces and parentheses; fields after its last ')' start at field 3.
        prefix, separator, suffix = stat.rpartition(")")
        fields = suffix.split()
        if not separator or int(prefix.partition(" (")[0]) != pid or len(fields) < 20:
            return "unknown", None
        state, ticks = fields[0], fields[19]
        if state not in ("R", "S", "D", "Z", "T", "t", "W", "X", "x", "K", "P", "I") or not ticks.isdecimal():
            return "unknown", None
        if state in ("Z", "X", "x"):
            return "gone", None
        return "alive", f"linux:{boot}:{ticks}"
    except (OSError, ValueError, UnicodeError):
        return "unknown", None


def probe_process(pid: int) -> tuple[str, str | None]:
    """Return alive/gone/unknown and a strong creation identity when available."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return "unknown", None
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ("gone", None) if ctypes.get_last_error() == 87 else ("unknown", None)
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
                return "unknown", None
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return "unknown", None
            if code.value != 259:  # STILL_ACTIVE
                return "gone", None
            return "alive", str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
        finally:
            kernel32.CloseHandle(handle)
    if sys.platform == "linux":
        return linux_process_identity(pid)
    return "unknown", None


def start_marker(pid: int) -> str | None:
    state, marker = probe_process(pid)
    return marker if state == "alive" else None


def process_status(turn: dict) -> str:
    pid, saved = turn.get("pid"), turn.get("pid_started")
    # Legacy ps timestamps are never upgraded or used to abandon a recorded turn.
    if not isinstance(saved, str) or not (re.fullmatch(r"[0-9]+", saved)
            or re.fullmatch(r"linux:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9]+", saved)):
        return "unknown"
    state, current = probe_process(pid)
    if state == "gone":
        return "gone"
    if state != "alive":
        return "unknown"
    if saved.startswith("linux:") != bool(current and current.startswith("linux:")):
        return "unknown"
    return "owned" if saved == current else "foreign"


def require_process_identity() -> None:
    if start_marker(os.getpid()) is None:
        raise Refused("reliable process identity is unavailable on this platform; cannot start or resume a turn")


def owned_and_alive(turn: dict) -> bool:
    return process_status(turn) == "owned"


def stop_tree(pid: int, marker: str | None) -> None:
    status = process_status({"pid": pid, "pid_started": marker})
    if status == "unknown":
        raise Refused("process identity is unknown; cannot stop this process tree")
    if status != "owned":
        return
    if os.name == "nt":
        result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30, check=False)
        if result.returncode and process_status({"pid": pid, "pid_started": marker}) not in ("gone", "foreign"):
            raise Refused("could not stop the owned process tree; inspect status before retrying")
        return
    try:
        os.killpg(pid, signal.SIGTERM)
        time.sleep(2)
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def refuse_batch_shell_syntax(executable: list[str], argv: list[str]) -> None:
    # Windows executes batch launchers through cmd even with shell=False.
    if is_batch_launcher(executable[0]) and any(
        re.search(r'[&|<>^%!"\r\n]', token) for token in argv
    ):
        raise Refused('batch launcher arguments contain shell syntax. Pass an absolute .exe path with '
                      '--executable "C:\\path\\to\\cli.exe" on start or open.')


def check_timeout(timeout: float | None) -> None:
    # No implicit limit: a duration comes only from the user or a real deadline.
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise Refused("timeout must be finite and greater than zero")


def turn_argv(run_dir: Path, meta: dict, kind: str, number: int) -> list[str]:
    adapter = meta["adapter"]
    problems = validate_adapter(adapter)
    if problems:
        raise Refused("recorded adapter is invalid: " + "; ".join(problems))
    prompt_path = run_dir / "turns" / str(number) / "prompt.md"
    argv = [*meta["executable"], *render(
        adapter, kind, meta["access"], meta["cwd"], meta.get("model"), meta.get("session_id"), str(prompt_path),
        effort=meta.get("effort"),
    )]
    refuse_batch_shell_syntax(meta["executable"], argv)
    return argv


def run_turn(run_dir: Path, meta: dict, kind: str, prompt: str, timeout: float | None) -> int:
    check_timeout(timeout)
    if reason := run_disabled_reason(meta, run_dir):
        raise Refused(f"adapter {meta['cli']!r} is disabled: {reason}")
    require_process_identity()
    adapter = meta["adapter"]
    number = len(meta["turns"]) + 1
    turn_dir = run_dir / "turns" / str(number)
    prompt_path = turn_dir / "prompt.md"
    argv = turn_argv(run_dir, meta, kind, number)

    kwargs: dict[str, Any] = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    kwargs["env"] = child_environment(adapter, meta["access"], meta["cwd"])
    stdout_path = turn_dir / ("events.jsonl" if adapter["output"]["format"] == "jsonl" else "stdout.txt")
    preassigned = meta.get("session_id") if adapter["session"]["source"] == "preassign" else None
    proc, pid_started = None, None
    started, timed_out, session = time.monotonic(), False, None
    end_rule = adapter["output"].get("end")
    # When the end event appeared, the output size last scanned for it, and whether the CLI was stopped after it.
    end_seen, scanned, lingered = None, -1, False
    try:
        # Reservation and PID publication share the lock with cancel and resume.
        with record_lock(run_dir):
            fresh = load_meta(run_dir)
            if len(fresh["turns"]) != number - 1:
                raise Refused("run changed while preparing the turn; inspect status before retrying")
            if fresh["turns"] and fresh["turns"][-1].get("state") not in TERMINAL:
                raise Refused("previous turn has no recorded end; inspect status before retrying")
            private_mkdir(turn_dir)
            private_write(prompt_path, prompt.encode("utf-8"))
            fresh["turns"].append({"number": number, "argv": argv, "state": "created", "created_at": now()})
            write_json(run_dir / "meta.json", fresh)
            # A file-backed stdin cannot block the recorder while sending a large prompt.
            with prompt_path.open("rb") as input_file, private_open(stdout_path, "wb") as out, private_open(turn_dir / "stderr.log", "wb") as err:
                try:
                    proc = subprocess.Popen(
                        argv, cwd=meta["cwd"], stdin=input_file if adapter["prompt"] == "stdin" else subprocess.DEVNULL,
                        stdout=out, stderr=err, **kwargs,
                    )
                except OSError as exc:
                    fresh["turns"][-1].update(state="launch-failed", error=str(exc), ended_at=now())
                    write_json(run_dir / "meta.json", fresh)
                    return 1
            pid_started = start_marker(proc.pid)
            fresh["turns"][-1].update(state="launched", pid=proc.pid, pid_started=pid_started, started_at=now())
            write_json(run_dir / "meta.json", fresh)

        while proc.poll() is None:
            if timeout is not None and time.monotonic() - started >= timeout:
                timed_out = True
                stop_tree(proc.pid, pid_started)
                break
            if session is None:
                events, _, text = read_events(stdout_path)
                if events or (text.strip() and adapter["output"]["format"] == "text"):
                    session = preassigned or (extract(events, adapter["session"]) if adapter["session"]["source"] == "event" else None)
                    if session:
                        update_turn(run_dir, number, state="session-known", session_id=session)
            if end_rule and end_seen is None:
                size = stdout_path.stat().st_size if stdout_path.is_file() else 0
                if size != scanned:
                    scanned = size
                    if any(matches(event, end_rule) for event in read_events(stdout_path)[0]):
                        end_seen = time.monotonic()
            elif end_seen is not None and time.monotonic() - end_seen >= END_GRACE:
                # Some CLIs print their final result and then never exit.
                lingered = True
                stop_tree(proc.pid, pid_started)
                break
            time.sleep(0.1)
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            stop_tree(proc.pid, pid_started)
            code = proc.wait(timeout=30)
    except BaseException as exc:
        if proc is not None:
            cleanup_error = None
            try:
                if proc.poll() is None:
                    stop_tree(proc.pid, pid_started)
                proc.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired, Refused) as cleanup:
                cleanup_error = str(cleanup)
            update_turn(
                run_dir, number, state="interrupted" if not cleanup_error else "launched",
                error=str(exc) or type(exc).__name__, cleanup_error=cleanup_error,
                **({"ended_at": now()} if not cleanup_error else {}),
            )
        raise

    events, malformed, text = read_events(stdout_path)
    if adapter["output"]["format"] == "text":
        malformed = 0
    parsed = parse_output(adapter, events, text, preassigned)
    session = parsed["session"] or session
    if parsed["final"] is not None:
        private_write(turn_dir / "final.md", parsed["final"].encode("utf-8"))
    if timed_out:
        state, result = "timed-out", 3
    elif (code == 0 or lingered) and parsed["final"] is not None and not parsed["error"]:
        state, result = "exited", 0
    else:
        state, result = "failed", 1
    final_meta = update_turn(
        run_dir, number, state=state, exit_code=code, ended_at=now(), malformed_lines=malformed,
        final_found=parsed["final"] is not None, error=parsed["error"], **({"session_id": session} if session else {}),
        **({"stopped_after_end": True} if lingered else {}),
    )
    return result if final_meta["turns"][number - 1]["state"] == state else 1


def interactive_argv(meta: dict, session: str) -> list[str]:
    template = meta["adapter"].get("interactive")
    if not template:
        return []
    executable = meta.get("executable", [meta["adapter"]["executable"]])
    return [*executable, *(t.replace("{session}", session) for t in template)]


def summary(run_dir: Path, *, turn: dict | None = None, diagnostics: RecordDiagnostics | None = None) -> dict:
    with record_lock(run_dir, diagnostics):
        meta = load_meta(run_dir)
    if turn is None:
        turn = meta["turns"][-1] if meta["turns"] else {}
    turn_dir = run_dir / "turns" / str(turn.get("number", 0))
    final = turn_dir / "final.md"
    session = meta.get("session_id")
    reason = run_disabled_reason(meta, run_dir)
    info = {
        "run_id": meta["run_id"], "run_dir": str(run_dir), "cli": meta["cli"], "verified": meta["adapter"].get("verified"),
        "mode": meta.get("mode", "headless"), "created_at": meta.get("created_at"), "cwd": meta["cwd"], "access": meta["access"], "model": meta.get("model"), "effort": meta.get("effort"), "session_id": session,
        "turn": turn.get("number"), "state": turn.get("state"), "exit_code": turn.get("exit_code"),
        "error": safe_turn_error(meta["cli"], turn, turn_dir), "final_file": str(final) if final.is_file() else None,
    }
    if turn.get("state") in RUNNING or turn.get("state") == "created":
        info["process_status"] = process_status(turn)
        info["process_alive"] = None if info["process_status"] == "unknown" else info["process_status"] == "owned"
    if turn.get("reported_at"):
        info.update(reported_at=turn["reported_at"], reported_marker=turn["reported_marker"])
    if turn.get("launch_unconfirmed"):
        info["launch_unconfirmed"] = True
    if reason:
        info["disabled_reason"] = reason
    if session and not reason and interactive_argv(meta, session):
        info["interactive_resume"] = {"cwd": meta["cwd"], "argv": interactive_argv(meta, session)}
    if meta.get("outcomes"):
        info["outcomes"] = meta["outcomes"]
    return info


# --- Commands ---------------------------------------------------------------

def check(entry: dict, exe: list[str]) -> dict:
    adapter = entry["adapter"]
    env = cli_environment()
    version = subprocess.run([*exe, "--version"], capture_output=True, timeout=60, env=env)
    missing, failed_help = [], []
    for item in adapter["help"]:
        out = subprocess.run([*exe, *item["args"]], capture_output=True, timeout=60, env=env)
        text = (out.stdout + out.stderr).decode("utf-8", errors="replace")
        if out.returncode:
            failed_help.append({"args": item["args"], "exit_code": out.returncode})
        missing += [f"{' '.join(item['args'])}: {flag}" for flag in item["flags"] if not re.search(
            r"(?<![\w-])" + re.escape(flag) + r"(?![\w-])", text,
        )]
    lines = (version.stdout + version.stderr).decode("utf-8", errors="replace").strip().splitlines()
    installed = lines[0].strip() if lines else ""
    verified = adapter.get("verified")
    report = {
        "cli": adapter["name"], "adapter": entry["path"], "source": entry["source"], "executable": exe[-1],
        "version": installed, "verified": verified, "missing_flags": missing,
        "failed_help": failed_help, "ok": version.returncode == 0 and not missing and not failed_help,
    }
    if verified and verified.get("version") and verified["version"] not in installed:
        report["version_drift"] = f"adapter verified on {verified['version']}; installed {installed}"
    if entry["overrides_bundled"]:
        report["overrides_bundled"] = True
    return report


def read_prompt(path: str) -> str:
    prompt = Path(path).read_text(encoding="utf-8")
    if not prompt.strip():
        raise Refused(f"prompt file is empty: {path}")
    return prompt


def cmd_list(args: argparse.Namespace) -> int:
    rows = []
    for name, entry in sorted(load_adapters(args.runs_dir).items()):
        adapter = entry["adapter"]
        rows.append({
            "cli": name, "source": entry["source"], "path": entry["path"],
            "usable": not entry["problems"] and not disabled_reason(adapter), "disabled_reason": disabled_reason(adapter),
            "problems": entry["problems"] or None, "verified": adapter.get("verified"),
            "access": sorted(adapter.get("access", {})) if isinstance(adapter.get("access"), dict) else None,
            "installed": bool(isinstance(adapter.get("executable"), str) and adapter["executable"] and shutil.which(adapter["executable"])),
            "overrides_bundled": entry["overrides_bundled"],
        })
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    entry = get_adapter(args.cli, args.runs_dir, allow_disabled=True)
    adapter = entry["adapter"]
    exe = resolve_executable(adapter, args.executable) if args.executable else [adapter["executable"]]
    cwd = str(Path(args.cwd).resolve()) if args.cwd else "<cwd>"
    result = {
        "cli": args.cli, "adapter": entry["path"], "source": entry["source"], "verified": adapter.get("verified"),
        "disabled_reason": disabled_reason(adapter), "usable": not disabled_reason(adapter),
        "prompt": "stdin" if adapter["prompt"] == "stdin" else "file <turn>/prompt.md",
        "access": args.access,
        "write_boundary": "CLI native permissions; no directory isolation promised" if args.access == "native-write" else args.access,
        "env": sorted(set(adapter.get("env", {})) | set(adapter.get("access_env", {}).get(args.access, {}))) or None,
        "start": [*exe, *render(adapter, "start", args.access, cwd, args.model, "<session-id>", "<prompt-file>", effort=args.effort)],
    }
    if adapter["session"]["source"] != "none":
        result["resume"] = [*exe, *render(adapter, "resume", args.access, cwd, args.model, "<session-id>", "<prompt-file>", effort=args.effort)]
    if adapter.get("notes"):
        result["notes"] = adapter["notes"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    entry = get_adapter(args.cli, args.runs_dir)
    report = check(entry, resolve_executable(entry["adapter"], args.executable))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


def cmd_start(args: argparse.Namespace) -> int:
    check_timeout(args.timeout)
    require_process_identity()
    entry = get_adapter(args.cli, args.runs_dir)
    adapter = entry["adapter"]
    if args.access not in adapter["access"]:
        raise Refused(f"{args.cli} does not offer {args.access}; it offers {', '.join(adapter['access'])}")
    exe = resolve_executable(adapter, args.executable)
    cwd = Path(args.cwd).resolve()
    if not cwd.is_dir():
        raise Refused(f"working directory not found: {cwd}")
    if args.model and args.model.startswith("-"):
        raise Refused("model must not start with '-'")
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{args.cli}-{secrets.token_hex(3)}"
    run_dir = runs_root(args.runs_dir) / run_id
    meta = {
        "run_id": run_id, "cli": args.cli, "adapter_path": entry["path"], "adapter": adapter, "executable": exe,
        "cwd": str(cwd), "access": args.access, "model": args.model, "effort": args.effort,
        "session_id": str(uuid.uuid4()) if adapter["session"]["source"] == "preassign" else None,
        "created_at": now(), "turns": [], "outcomes": [],
    }
    turn_argv(run_dir, meta, "start", 1)
    report = check(entry, exe)
    if not report["ok"]:
        raise Refused(f"{args.cli} failed the preflight check: {json.dumps(report, ensure_ascii=False)}")
    prompt = read_prompt(args.prompt_file)
    meta["version"] = report["version"]
    private_mkdir(run_dir.parent, exist_ok=True)
    private_mkdir(run_dir)
    write_json(run_dir / "meta.json", meta)
    extra = {"window": open_watch_window(run_dir, 1)} if args.window else {}
    if args.detach:
        return run_detached(run_dir, "start", args.prompt_file, args.timeout, extra)
    announce(run_dir, 1, extra.get("window"))
    code = run_turn(run_dir, meta, "start", prompt, args.timeout)
    print(json.dumps({**summary(run_dir), **extra}, ensure_ascii=False, indent=2))
    return code


def cmd_resume(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    with record_lock(run_dir):
        meta = load_meta(run_dir)
    if reason := run_disabled_reason(meta, run_dir):
        raise Refused(f"adapter {meta['cli']!r} is disabled: {reason}")
    require_process_identity()
    last = meta["turns"][-1] if meta["turns"] else {}
    if last.get("state") in RUNNING or last.get("state") == "created":
        status = process_status(last)
        if status == "owned":
            raise Refused(f"turn {last['number']} is still running; wait for it or cancel it")
        if status == "unknown":
            raise Refused("process identity is unknown; inspect the session manually, without automatic cancellation or recovery")
        raise Refused(
            f"turn {last.get('number')} has no recorded end; check the backend session, "
            "then run `cancel` to mark it abandoned before resuming"
        )
    if meta["adapter"]["session"]["source"] == "none":
        raise Refused(f"{meta['cli']} runs one turn only; start a new run")
    if not meta.get("session_id"):
        raise Refused("no session ID was recorded, so there is nothing to resume; start a new run")
    prompt = read_prompt(args.prompt_file)
    check_timeout(args.timeout)
    number = len(meta["turns"]) + 1
    turn_argv(run_dir, meta, "resume", number)
    extra = {"window": open_watch_window(run_dir, number)} if args.window else {}
    if args.detach:
        return run_detached(run_dir, "resume", args.prompt_file, args.timeout, extra)
    announce(run_dir, number, extra.get("window"))
    code = run_turn(run_dir, meta, "resume", prompt, args.timeout)
    print(json.dumps({**summary(run_dir), **extra}, ensure_ascii=False, indent=2))
    return code


def announce(run_dir: Path, number: int, window: dict | None) -> None:
    """Before the turn runs, tell a caller that runs it in the background how to follow it; stdout keeps only the summary."""
    argv = watch_argv(run_dir)
    command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
    note = "" if window is None else (f"; a progress window shows it in {WINDOW_GROUP}" if window["opened"]
                                      else f"; no progress window opened ({window['reason']})")
    print(f"run {run_dir.name} turn {number} started{note}; follow it with: {command}", file=sys.stderr, flush=True)


def run_detached(run_dir: Path, kind: str, prompt_file: str, timeout: float | None, extra: dict) -> int:
    """Hand the turn to a recorder outside the caller's process group, and return once the turn launches."""
    with record_lock(run_dir):
        number = len(load_meta(run_dir)["turns"]) + 1
    script = str(Path(__file__).resolve())
    argv = [
        sys.executable, script, "_turn", run_dir.name, "--kind", kind,
        "--prompt-file", str(Path(prompt_file).resolve()), "--runs-dir", str(run_dir.parent),
        *(["--timeout", repr(timeout)] if timeout is not None else []),
    ]
    survives: bool | None = None
    with private_open(run_dir / "recorder.log", "ab") as log:
        options: dict[str, Any] = {"cwd": str(run_dir), "stdin": subprocess.DEVNULL, "stdout": log, "stderr": log}
        if os.name == "nt":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            try:
                recorder = subprocess.Popen(argv, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options)
                survives = True
            except OSError:
                # The caller's job forbids breakaway, so closing that job may also end the recorder.
                recorder = subprocess.Popen(argv, creationflags=flags, **options)
                survives = False
        else:
            # A new session outlives the caller's process group and terminal, not a cgroup or container teardown.
            recorder = subprocess.Popen(argv, start_new_session=True, **options)
    recorder_started = start_marker(recorder.pid)
    deadline = time.monotonic() + DETACH_WAIT
    while True:
        with record_lock(run_dir):
            turns = load_meta(run_dir)["turns"]
        state = turns[number - 1].get("state") if len(turns) >= number else None
        if state not in (None, "created") or recorder.poll() is not None or time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    if state in (None, "created"):
        tail = (run_dir / "recorder.log").read_bytes().decode("utf-8", errors="replace")[-2000:].strip()
        raise Refused(f"the detached recorder did not launch turn {number}; see {run_dir / 'recorder.log'}: {tail}")
    info = summary(run_dir)
    info.update(
        detached=True, recorder_pid=recorder.pid, recorder_pid_started=recorder_started, survives_caller=survives,
        watch=watch_argv(run_dir), **extra,
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if state in RUNNING else turn_code(state)


def cmd_turn(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    with record_lock(run_dir):
        meta = load_meta(run_dir)
    code = run_turn(run_dir, meta, args.kind, read_prompt(args.prompt_file), args.timeout)
    print(json.dumps(summary(run_dir), ensure_ascii=False, indent=2))
    return code


def turn_code(state: str | None, exit_code: int | None = None) -> int:
    if state == "exited" or (state == "closed" and exit_code in (None, 0)):
        return 0
    return 3 if state == "timed-out" else 1


def select_turn(run_dir: Path, requested: int | None) -> int:
    """The requested turn, else the latest; waits up to DETACH_WAIT for a turn not yet recorded."""
    if requested is not None and requested < 1:
        raise Refused("turn numbers start at 1")
    deadline = time.monotonic() + DETACH_WAIT
    while True:
        with record_lock(run_dir):
            turns = load_meta(run_dir)["turns"]
        number = requested or len(turns) or 1
        if number <= len(turns):
            return number
        if time.monotonic() >= deadline:
            raise Refused(f"run has no turn {number}")
        time.sleep(0.2)


class TurnFollower:
    """Polls one turn's record and output, passing new output bytes to `consume`."""

    def __init__(self, run_dir: Path, number: int, stream: Path | None, consume=None, *, until_report: bool = False) -> None:
        self.run_dir, self.number, self.stream, self.consume = run_dir, number, stream, consume
        self.offset, self.stalled_since = 0, None
        self.until_report, self.reported_marker = until_report, None

    def step(self) -> tuple[dict, str | None] | None:
        """One poll: the last turn record and, for a stall, the message explaining it; None while the turn runs."""
        with record_lock(self.run_dir):
            turn = load_meta(self.run_dir)["turns"][self.number - 1]
        # Read after the state so that a terminal state also covers every byte written before it.
        if self.stream is not None and self.stream.is_file():
            with self.stream.open("rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
            self.offset += len(chunk)
            if chunk and self.consume:
                self.consume(chunk)
        state = turn.get("state")
        self.reported_marker = turn.get("reported_marker")
        if state in TERMINAL or (self.until_report and state != "cancelling" and turn.get("reported_at")):
            return turn, None
        if state == "created" and "pid" not in turn:
            problem = f"turn {self.number} was created but never launched; inspect status"
        elif process_status(turn) in ("gone", "foreign"):
            problem = f"turn {self.number} is still {state} but its process is gone; run status, then cancel to reconcile"
        else:
            problem = None
        if problem is None:
            self.stalled_since = None
        else:
            self.stalled_since = self.stalled_since or time.monotonic()
            if time.monotonic() - self.stalled_since >= WATCH_GRACE:
                return turn, problem
        if self.consume:
            self.consume(b"")
        return None


def follow_turn(run_dir: Path, number: int, stream: Path | None, consume=None, *, until_report: bool = False) -> tuple[dict, str | None]:
    """Return the turn record at its end, a stall, or optionally report delivery."""
    follower = TurnFollower(run_dir, number, stream, consume, until_report=until_report)
    while (result := follower.step()) is None:
        time.sleep(0.5)
    return result


TURN_ENDINGS = {
    "exited": ("finished", "跑完了"), "closed": ("closed", "已关闭"), "failed": ("failed", "失败了"),
    "timed-out": ("timed out", "超时了"), "cancelled": ("cancelled", "已取消"), "launch-failed": ("failed to launch", "没能启动"),
    "interrupted": ("interrupted", "被中断"), "abandoned": ("abandoned", "已放弃"),
}


def cell_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def fit_width(text: str, columns: int) -> str:
    """One line no wider than `columns` terminal cells, counting wide CJK characters as two."""
    text = " ".join(text.split())
    if cell_width(text) <= columns:
        return text
    kept, used = [], 0
    for ch in text:
        used += 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if used > columns - 1:
            break
        kept.append(ch)
    return "".join(kept) + "…"


def clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def turn_elapsed(turn: dict) -> float | None:
    begun = utc_time(turn.get("started_at") or turn.get("created_at"))
    if begun is None:
        return None
    ended = utc_time(turn.get("ended_at")) or datetime.now(timezone.utc)
    return (ended - begun).total_seconds()


def utc_time(stamp: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(stamp)) if stamp else None
    except ValueError:
        return None


def enable_terminal_sequences() -> bool:
    """True when stdout is a terminal that interprets cursor and scroll-region sequences."""
    if not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return os.environ.get("TERM") != "dumb"
    import ctypes
    kernel = ctypes.windll.kernel32
    handle = kernel.GetStdHandle(-11)
    mode = ctypes.c_uint32()
    return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 0x0004))


class StatusArea:
    """A few fixed lines at the bottom of the terminal; everything printed above them scrolls."""

    def __init__(self, height: int) -> None:
        self.height, self.size = height, None

    def layout(self) -> os.terminal_size:
        size = shutil.get_terminal_size()
        if size != self.size:
            self.size = size
            sys.stdout.write(f"\x1b[1;{max(1, size.lines - self.height)}r")
        return size

    def scroll(self, text: str) -> None:
        size = self.layout()
        sys.stdout.write(f"\x1b7\x1b[{max(1, size.lines - self.height)};1H\n{text}\x1b8")
        sys.stdout.flush()

    def draw(self, lines: list[str]) -> None:
        size = self.layout()
        rows = ["─" * size.columns, *lines][:self.height]
        out = "\x1b7"
        for offset, line in enumerate(rows):
            style = "\x1b[2m" if offset == 0 else "\x1b[1m" if offset == 1 else ""
            out += f"\x1b[{size.lines - self.height + 1 + offset};1H\x1b[2K{style}{line if offset == 0 else fit_width(line, size.columns)}\x1b[0m"
        sys.stdout.write(out + "\x1b8")
        sys.stdout.flush()

    def close(self) -> None:
        size = shutil.get_terminal_size()
        clear = "".join(f"\x1b[{row};1H\x1b[2K" for row in range(size.lines - self.height + 1, size.lines + 1))
        sys.stdout.write(f"{clear}\x1b[r\x1b[{max(1, size.lines - self.height)};1H\n")
        sys.stdout.flush()


def grok_failure_reason(error: str | None, stderr_path: Path) -> str:
    recorded = (error or "").casefold()
    evidence = recorded
    if recorded in ("", "cancelled", "error_during_execution"):
        try:
            with stderr_path.open("rb") as stderr:
                size = stderr.seek(0, os.SEEK_END)
                stderr.seek(max(0, size - 8192))
                evidence += stderr.read(8192).decode("utf-8", errors="replace").casefold()
        except OSError:
            pass
    # Raw diagnostics can contain credentials or URLs with private query parameters.
    if "unknown model id" in evidence:
        return "unknown model id · 模型目录缺少指定模型"
    if "headless run cannot ask for approval" in evidence:
        return "headless approval required · 工具调用需要审批 (see stderr.log)"
    if recorded:
        return "Grok execution error · 执行失败 (see events.jsonl)"
    return "no usable reply · 未取得回复 (see stderr.log)"


def safe_turn_error(cli: str, turn: dict, turn_dir: Path) -> str | None:
    error = turn.get("error")
    if cli == "grok" and turn.get("state") == "failed":
        return grok_failure_reason(error, turn_dir / "stderr.log")
    # Arbitrary CLI diagnostics can contain secrets in any format. Keep the original in the run record.
    return "CLI error (see private run logs)" if error else None


class TurnView:
    """Renders one turn's output as progress lines, each prefixed with `label` when several runs share a screen."""

    def __init__(self, run_dir: Path, number: int, label: str = "") -> None:
        with record_lock(run_dir):
            self.meta = load_meta(run_dir)
        adapter = self.meta["adapter"]
        rules = adapter.get("progress")
        if rules is None:
            # Progress rules only render output, so the current adapter may supply them for an older snapshot.
            current = load_adapters(str(run_dir.parent)).get(self.meta["cli"])
            rules = current["adapter"].get("progress") if current and not current["problems"] else None
        self.rules = rules or []
        self.text_output = adapter["output"]["format"] == "text"
        self.number, self.label, self.prefix = number, label, f"[{label}] " if label else ""
        self.turn_dir = run_dir / "turns" / str(number)
        stream = self.turn_dir / ("stdout.txt" if self.text_output else "events.jsonl")
        self.follower = TurnFollower(run_dir, number, stream, self.consume)
        self.pending, self.seen, self.heartbeat = b"", 0, time.monotonic()
        self.area: StatusArea | None = None
        self.latest, self.ended = "", None
        self.report_announced = False

    def say(self, text: str) -> None:
        if self.area:
            self.area.scroll(self.prefix + text)
        else:
            print(self.prefix + text, flush=True)

    def status(self) -> str:
        """One line for the status area: state, elapsed time, events, and what the turn is doing now."""
        with record_lock(self.follower.run_dir):
            turn = load_meta(self.follower.run_dir)["turns"][self.number - 1]
        elapsed = turn_elapsed(turn)
        if self.ended:
            english, chinese = TURN_ENDINGS.get(self.ended, (self.ended, self.ended))
            return f"{self.label or self.meta['cli']} {english} {chinese} · {clock(elapsed or 0)}"
        now = re.split(r"。|\. |\n", re.sub(r"^\[[^\]]*\] ", "", self.latest), maxsplit=1)[0] if self.latest else "starting 启动中"
        return f"{self.label or self.meta['cli']} · running 运行中 · {clock(elapsed or 0)} · {self.seen} events · 当前 now: {now}"

    def show(self, line: bytes) -> None:
        text = line.decode("utf-8", errors="replace").rstrip("\r")
        if self.text_output:
            self.say(text)
            self.latest = text or self.latest
            return
        try:
            event = json.loads(text)
        except ValueError:
            return
        if isinstance(event, dict):
            self.seen += 1
            for out in progress_lines(self.rules, event):
                self.say(out)
                self.latest = out

    def consume(self, chunk: bytes) -> None:
        *lines, self.pending = (self.pending + chunk).split(b"\n")
        for line in lines:
            self.show(line)
        if not self.rules and not self.text_output and time.monotonic() - self.heartbeat >= 10:
            self.say(f"... {self.seen} events so far")
            self.heartbeat = time.monotonic()

    def finish(self, turn: dict, problem: str | None) -> int:
        if problem:
            self.say(problem)
            return 2
        if self.pending.strip():
            self.show(self.pending)
        final = self.turn_dir / "final.md"
        if not self.rules and not self.text_output and final.is_file():
            for line in final.read_text(encoding="utf-8", errors="replace").splitlines()[:20]:
                self.say(line)
        state = turn["state"]
        self.ended = state
        english, chinese = TURN_ENDINGS.get(state, (state, state))
        details = [f"turn {self.number} {state}"]
        if turn.get("exit_code") is not None:
            details.append(f"exit {turn['exit_code']}")
        if (elapsed := turn_elapsed(turn)) is not None:
            details.append(f"用时 took {clock(elapsed)}")
        title = f"══ {self.meta['cli']} {english} · {chinese} ══"
        code = turn_code(state, turn.get("exit_code"))
        if self.area:
            title = f"\x1b[1;{32 if code == 0 else 33 if code == 3 else 31}m{title}\x1b[0m"
        self.say(f"{title}  {' · '.join(details)}")
        if reason := safe_turn_error(self.meta["cli"], turn, self.turn_dir):
            self.say(f"error 错误: {reason}")
        self.say(f"result 结果: {final if final.is_file() else 'none'}")
        self.say("Tell the agent that started this run · 去告诉发起它的 agent")
        return code


def active_headless_runs(root: Path) -> tuple[list[Path], list[str]]:
    """Headless runs whose latest turn has not ended, oldest first, and the IDs of those whose process is gone."""
    found, stale = [], []
    for run_dir in sorted(p for p in root.iterdir() if (p / "meta.json").is_file()) if root.is_dir() else []:
        try:
            info = summary(run_dir)
        except Refused:
            continue
        if info["mode"] == "headless" and (info["state"] in RUNNING or info["state"] == "created"):
            (stale if info.get("process_status") in ("gone", "foreign") else found).append(run_dir.name)
    return [root / name for name in found], stale


def cmd_watch(args: argparse.Namespace) -> int:
    if args.run_id is None:
        if args.turn is not None:
            raise Refused("--turn needs a run ID")
        run_dirs, stale = active_headless_runs(runs_root(args.runs_dir))
        if stale:
            print(f"skipping {len(stale)} run(s) recorded as running whose process is gone: {', '.join(stale)}; "
                  "run status, then cancel to reconcile", flush=True)
        if not run_dirs:
            print("no active headless runs; `runs` lists the recorded ones", flush=True)
            code = 0
        elif len(run_dirs) == 1:
            code = watch_one(run_dirs[0])
        else:
            code = watch_many(run_dirs)
    else:
        code = watch_one(run_path(args), args.turn)
    if args.hold:
        hold_window("press Enter to close · 按回车关闭")
    return code


def status_area(views: list[TurnView]) -> StatusArea | None:
    """On a terminal that supports it, keep a status line per view below the scrolling output."""
    if not enable_terminal_sequences() or shutil.get_terminal_size().lines < len(views) + 6:
        return None
    area = StatusArea(len(views) + 1)
    for view in views:
        view.area = area
    return area


def follow_views(views: list[TurnView], area: StatusArea | None) -> list[int]:
    codes: dict[int, int] = {}
    try:
        while len(codes) < len(views):
            for index, view in enumerate(views):
                if index in codes:
                    continue
                result = view.follower.step()
                if view.follower.reported_marker is not None and not view.report_announced:
                    view.say(f"report delivered: {view.follower.reported_marker}")
                    view.report_announced = True
                if result is not None:
                    codes[index] = view.finish(*result)
            if area:
                area.draw([view.status() for view in views])
            if len(codes) < len(views):
                time.sleep(0.5)
    finally:
        if area:
            area.close()
    return [codes[index] for index in range(len(views))]


def watch_one(run_dir: Path, turn: int | None = None) -> int:
    view = TurnView(run_dir, select_turn(run_dir, turn))
    area = status_area([view])
    view.say(f"watching {view.meta['cli']} run {view.meta['run_id']} turn {view.number}; Ctrl+C stops watching, not the run")
    return follow_views([view], area)[0]


def watch_many(run_dirs: list[Path]) -> int:
    views = []
    for run_dir in run_dirs:
        with record_lock(run_dir):
            cli = load_meta(run_dir)["cli"]
        views.append(TurnView(run_dir, select_turn(run_dir, None), f"{cli} {run_dir.name[-6:]}"))
    area = status_area(views)
    message = (f"watching {len(views)} active runs: " + ", ".join(f"[{view.label}] {view.meta['run_id']}" for view in views)
               + "; Ctrl+C stops watching, not the runs")
    if area:
        area.scroll(message)
    else:
        print(message, flush=True)
    return max(follow_views(views, area))


def cmd_wait(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    number = select_turn(run_dir, args.turn)
    turn, problem = follow_turn(run_dir, number, None, until_report=True)
    info = summary(run_dir, turn=turn)
    if problem:
        info["problem"] = problem
    print(json.dumps(info, ensure_ascii=False, indent=2))
    if problem:
        return 2
    if turn.get("reported_at") and turn["state"] not in ("cancelled", "abandoned"):
        return 0
    return turn_code(turn["state"], turn.get("exit_code"))


def windows_desktop() -> str | None:
    """Return this process's window station and desktop, such as WinSta0\\Default, or None when unknown."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetProcessWindowStation.restype = wintypes.HANDLE
    user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                                 ctypes.POINTER(wintypes.DWORD)]
    user32.GetUserObjectInformationW.restype = wintypes.BOOL
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def name(handle: int | None) -> str | None:
        # Both handles belong to the process and must not be closed.
        buffer = ctypes.create_unicode_buffer(256)
        if not handle or not user32.GetUserObjectInformationW(handle, 2, buffer, ctypes.sizeof(buffer), None):  # UOI_NAME
            return None
        return buffer.value

    station = name(user32.GetProcessWindowStation())
    desktop = name(user32.GetThreadDesktop(kernel32.GetCurrentThreadId()))
    return f"{station}\\{desktop}" if station and desktop else None


def open_window(argv: list[str], cwd: str, title: str) -> dict:
    """Run argv in a terminal window the user can see, without building a shell command string."""
    if os.name == "nt":
        # A window opens on the caller's desktop; a sandboxed caller's desktop is one the user never sees.
        desktop = windows_desktop()
        if desktop and desktop.lower() != "winsta0\\default":
            return {"opened": False, "via": None,
                    "reason": f"this process runs on desktop {desktop}, not the user's WinSta0\\Default; follow the run with watch"}
        wt = shutil.which("wt")
        # Windows Terminal splits its own command line on ';', so such argv falls back to a console window.
        if wt and not any(";" in token for token in (title, cwd, *argv)):
            try:
                tab = subprocess.run(
                    [wt, "-w", WINDOW_GROUP, "new-tab", "--title", title, "-d", cwd, *argv],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
                )
                if tab.returncode == 0:
                    return {"opened": True, "via": "wt-tab", "reason": None}
            except (OSError, subprocess.TimeoutExpired):
                pass
        flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
        for extra in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):
            try:
                subprocess.Popen(argv, cwd=cwd, creationflags=flags | extra)
                return {"opened": True, "via": "console", "reason": None}
            except OSError as exc:
                error = str(exc)
        return {"opened": False, "via": None, "reason": f"could not open a console window: {error}"}
    if sys.platform == "linux":
        terminal = shutil.which("x-terminal-emulator")
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) or not terminal:
            return {"opened": False, "via": None, "reason": "no graphical terminal: DISPLAY/WAYLAND_DISPLAY is unset or x-terminal-emulator is missing"}
        try:
            proc = subprocess.Popen([terminal, "-e", *argv], cwd=cwd, start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return {"opened": False, "via": None, "reason": f"could not start x-terminal-emulator: {exc}"}
        # Some terminals hand the window to a server and exit 0 at once; a quick nonzero exit means no window.
        try:
            code = proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            code = None
        if code:
            return {"opened": False, "via": None, "reason": f"x-terminal-emulator exited with code {code} right after launch"}
        return {"opened": True, "via": "x-terminal-emulator", "reason": None}
    return {"opened": False, "via": None, "reason": "windows open only on Windows and Linux desktops"}


def watch_argv(run_dir: Path, number: int | None = None, hold: bool = False) -> list[str]:
    turn = ["--turn", str(number)] if number else []
    return [sys.executable, str(Path(__file__).resolve()), "watch", run_dir.name, *turn,
            *(["--hold"] if hold else []), "--runs-dir", str(run_dir.parent)]


def open_watch_window(run_dir: Path, number: int) -> dict:
    with record_lock(run_dir):
        cli = load_meta(run_dir)["cli"]
    return open_window(watch_argv(run_dir, number, hold=True), str(run_dir), f"{cli} {run_dir.name}")


def cmd_runs(args: argparse.Namespace) -> int:
    root = runs_root(args.runs_dir)
    run_dirs = sorted((p for p in root.iterdir() if (p / "meta.json").is_file()), reverse=True) if root.is_dir() else []
    rows = []
    for run_dir in run_dirs:
        if len(rows) >= args.limit:
            break
        try:
            info = summary(run_dir)
        except Refused as exc:
            rows.append({"run_id": run_dir.name, "error": str(exc)})
            continue
        active = info["state"] in RUNNING or info["state"] == "created"
        if args.active and not active:
            continue
        row = {key: info.get(key) for key in ("run_id", "cli", "model", "effort", "mode", "access", "created_at", "turn", "state", "process_status")}
        if active and info["mode"] == "headless":
            row["watch"] = watch_argv(run_dir)
        elif not active and info.get("interactive_resume"):
            row["interactive_resume"] = info["interactive_resume"]
        rows.append(row)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    report_path = getattr(args, "report", None)
    markers = getattr(args, "marker", None)
    if markers and report_path is None:
        raise Refused("--marker requires --report")
    if report_path is not None and not markers:
        raise Refused("--report requires --marker")
    # The receiver runs in --cwd, so a relative path could name a different file for each side.
    if report_path is not None and not Path(report_path).is_absolute():
        raise Refused("--report must be an absolute path")
    # An old report already ending in a marker would count as delivered as soon as the receiver touches it.
    if report_path is not None and Path(report_path).exists():
        raise Refused("--report path already exists; give this run a new report path")
    report_fields = {"report": str(Path(report_path).resolve()), "markers": markers} if report_path is not None else {}
    require_process_identity()
    entry = get_adapter(args.cli, args.runs_dir)
    adapter = entry["adapter"]
    if not adapter.get("interactive_start"):
        raise Refused(f"{args.cli} has no interactive_start template; run it headless with start instead")
    if args.access not in adapter["access"]:
        raise Refused(f"{args.cli} does not offer {args.access}; it offers {', '.join(adapter['access'])}")
    exe = resolve_executable(adapter, args.executable)
    cwd = Path(args.cwd).resolve()
    if not cwd.is_dir():
        raise Refused(f"working directory not found: {cwd}")
    if args.model and args.model.startswith("-"):
        raise Refused("model must not start with '-'")
    prompt = read_prompt(args.prompt_file)
    run_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{args.cli}-{secrets.token_hex(3)}"
    run_dir = runs_root(args.runs_dir) / run_id
    prompt_path = run_dir / "turns" / "1" / "prompt.md"
    session = str(uuid.uuid4())
    # Only this pointer travels on the command line; the brief itself stays in the recorded file.
    opening = f"Read the brief at {prompt_path} and follow it. When you finish, give your final report and stop."
    argv = [*exe, *render(adapter, "interactive_start", args.access, str(cwd), args.model, session, None,
                          opening=opening, run_name=run_id, effort=args.effort)]
    refuse_batch_shell_syntax(exe, argv)
    report = check(entry, exe)
    if not report["ok"]:
        raise Refused(f"{args.cli} failed the preflight check: {json.dumps(report, ensure_ascii=False)}")
    private_mkdir(run_dir.parent, exist_ok=True)
    private_mkdir(prompt_path.parent)
    write_json(run_dir / "meta.json", {
        "run_id": run_id, "cli": args.cli, "adapter_path": entry["path"], "adapter": adapter, "executable": exe,
        "version": report["version"], "cwd": str(cwd), "access": args.access, "model": args.model, "effort": args.effort, "mode": "interactive",
        "session_id": session, "created_at": now(), "outcomes": [],
        "turns": [{"number": 1, "kind": "interactive", "argv": argv, "state": "created", "created_at": now(), **report_fields}],
    })
    private_write(prompt_path, prompt.encode("utf-8"))
    host = [sys.executable, str(Path(__file__).resolve()), "_host", run_id, "--runs-dir", str(run_dir.parent)]
    window = open_window(host, str(cwd), f"{args.cli} {run_id}")
    if not window["opened"]:
        update_turn(run_dir, 1, state="launch-failed", error=window["reason"], ended_at=now())
        print(json.dumps({**summary(run_dir), "window": window}, ensure_ascii=False, indent=2))
        return 1
    deadline = time.monotonic() + DETACH_WAIT
    while True:
        with record_lock(run_dir):
            state = load_meta(run_dir)["turns"][0].get("state")
        if state != "created" or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    info = {**summary(run_dir), "window": window,
            "wait": [sys.executable, str(Path(__file__).resolve()), "wait", run_id, "--runs-dir", str(run_dir.parent)]}
    state = info["state"]
    if state == "created":
        info["problem"] = "the window opened but its host did not start; check the window"
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if state in RUNNING else 2 if state == "created" else turn_code(state, info["exit_code"])


def hold_window(message: str) -> None:
    """Keep a window readable until the user presses Enter; do nothing without a terminal."""
    if sys.stdin.isatty():
        try:
            input(message)
        except EOFError:
            pass


_CLOSE_HANDLERS: list[Any] = []


def on_window_close(callback) -> None:
    """Best effort: record the turn before the terminal kills this process."""
    if os.name == "nt":
        import ctypes

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)
        def handler(event: int) -> bool:
            if event in (2, 5, 6):  # CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT
                callback("window")
            return False

        _CLOSE_HANDLERS.append(handler)  # ctypes callbacks must stay referenced
        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(handler, True)
    else:
        def hangup(*_: object) -> None:
            callback("window")
            os._exit(129)

        signal.signal(signal.SIGHUP, hangup)


def delivered_marker(path: Path, started: float, markers: list[str]) -> str | None:
    try:
        if not path.is_file():
            return None
        with path.open(encoding="utf-8-sig", errors="replace") as handle:
            if os.fstat(handle.fileno()).st_mtime <= started:
                return None
            last = next((line.strip() for line in reversed(handle.read().splitlines()) if line.strip()), "")
    except (OSError, ValueError):
        return None
    return last if last and last in markers else None


def record_delivery(run_dir: Path, number: int, marker: str) -> bool:
    """Whether the record is settled (delivery written, or the turn no longer needs it); False means retry."""
    # A failed update must not end the host: it still has to record the CLI's exit.
    try:
        with record_lock(run_dir):
            current = load_meta(run_dir)
            active = current["turns"][number - 1]
            if active.get("state") == "interactive" and not active.get("reported_at"):
                active.update(reported_at=datetime.now(timezone.utc).isoformat(), reported_marker=marker)
                write_json(run_dir / "meta.json", current)
    except (Refused, OSError):
        return False
    return True


def cmd_host(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    with record_lock(run_dir):
        meta = load_meta(run_dir)
        turn = meta["turns"][-1]
        if turn.get("state") != "created":
            raise Refused(f"turn {turn.get('number')} is already {turn.get('state')}")
        number = turn["number"]
        report_path = Path(turn["report"]) if turn.get("report") else None
        started = datetime.now(timezone.utc)
        turn.update(state="interactive", pid=os.getpid(), pid_started=start_marker(os.getpid()),
                    started_at=started.isoformat() if report_path is not None else now())
        write_json(run_dir / "meta.json", meta)

    def record_closed(by: str, **fields: object) -> str | None:
        # The first ending wins: a window close recorded first is not overwritten by the CLI's exit.
        try:
            with record_lock(run_dir):
                meta = load_meta(run_dir)
                turn = meta["turns"][number - 1]
                state = turn["state"]
                if state not in TERMINAL:
                    state = "cancelled" if state == "cancelling" else "closed"
                    ended_at = now()
                    if state == "cancelled":
                        turn["cancelled_at"] = ended_at
                    turn.update(state=state, ended_at=ended_at, closed_by=by, **fields)
                    write_json(run_dir / "meta.json", meta)
                return state
        except (Refused, OSError):
            return None

    on_window_close(record_closed)
    # Ctrl+C belongs to the CLI in this console; a Python handler, unlike SIG_IGN, is not inherited.
    signal.signal(signal.SIGINT, lambda *_: None)
    try:
        cli = subprocess.Popen(turn["argv"], cwd=meta["cwd"], env=child_environment(meta["adapter"], meta["access"], meta["cwd"]))
    except OSError as exc:
        update_turn(run_dir, number, state="launch-failed", error=str(exc), ended_at=now())
        print(f"could not start {meta['cli']}: {exc}", flush=True)
        code = 1
    else:
        update_turn(run_dir, number, cli_pid=cli.pid)
        if report_path is not None:
            while True:
                try:
                    exit_code = cli.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    exit_code = None
                marker = delivered_marker(report_path, started.timestamp(), turn["markers"])
                if marker and record_delivery(run_dir, number, marker):
                    if exit_code is None:
                        exit_code = cli.wait()
                    break
                if exit_code is not None:
                    break
        else:
            exit_code = cli.wait()
        state = record_closed("cli-exit", exit_code=exit_code)
        result = f"is recorded as {state}" if state else "could not be updated"
        print(f"\n{meta['cli']} exited with code {exit_code}. Run {meta['run_id']} {result}.", flush=True)
        code = 0
    hold_window("press Enter to close this window")
    return code


def cmd_cancel(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    with record_lock(run_dir):
        meta = load_meta(run_dir)
        last = meta["turns"][-1] if meta["turns"] else {}
        if last.get("state") == "cancelling" and last.get("cancel_owner"):
            owner_status = process_status(last["cancel_owner"])
            if owner_status in ("owned", "unknown"):
                raise Refused("cancellation has no recorded end or its owner identity is unknown; inspect before retrying")
        if last.get("state") not in RUNNING and last.get("state") != "created":
            raise Refused(f"turn {last.get('number')} already ended as {last.get('state')}; nothing to cancel")
        launch_unconfirmed = last.get("state") == "created" and last.get("pid") is None
        status = None if launch_unconfirmed else process_status(last)
        if status == "unknown":
            raise Refused("process identity is unknown; inspect the session manually before any cancellation or recovery")
        alive = status == "owned"
        owner_marker = start_marker(os.getpid()) if alive else None
        if alive and owner_marker is None:
            raise Refused("cancellation owner identity is unknown; inspect before retrying")
        last.update(state="cancelling" if alive else "abandoned")
        if alive:
            last["cancel_owner"] = {"pid": os.getpid(), "pid_started": owner_marker}
        if not alive:
            last["abandoned_at"] = now()
        if launch_unconfirmed:
            last["launch_unconfirmed"] = True
        write_json(run_dir / "meta.json", meta)
    if launch_unconfirmed:
        print("Launch was unconfirmed. Check manually: a CLI process may still be running untracked.", file=sys.stderr)
    if alive:
        try:
            # Check the marker again after releasing the metadata lock.
            stop_tree(last["pid"], last["pid_started"])
            deadline = time.monotonic() + 5
            while process_status(last) == "owned" and time.monotonic() < deadline:
                time.sleep(0.05)
            if process_status(last) not in ("gone", "foreign"):
                raise Refused("process still exists or its identity is unknown after cancellation")
        except (OSError, subprocess.TimeoutExpired, Refused) as exc:
            update_turn(run_dir, last["number"], state="launched", cancel_error=str(exc))
            raise Refused("cancellation failed; inspect status before retrying") from exc
        update_turn(run_dir, last["number"], state="cancelled", cancelled_at=now())
    print(json.dumps(summary(run_dir), ensure_ascii=False, indent=2))
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    run_dir = run_path(args)
    diagnostics = RecordDiagnostics()
    with record_lock(run_dir, diagnostics):
        meta = load_meta(run_dir)
        meta.setdefault("outcomes", []).append({"at": now(), "outcome": args.outcome, "note": args.note})
        write_json(run_dir / "meta.json", meta, diagnostics)
    print(json.dumps(summary(run_dir, diagnostics=diagnostics), ensure_ascii=False, indent=2))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    print(json.dumps(summary(run_path(args)), ensure_ascii=False, indent=2))
    return 0


def run_path(args: argparse.Namespace) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.run_id):
        raise Refused("run ID must be a directory name, not a path")
    return runs_root(args.runs_dir) / args.run_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, description: str, exit_codes: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=argparse.SUPPRESS if name.startswith("_") else description,
                           description=description, epilog=f"Exit codes {exit_codes}.")
        p.add_argument("--runs-dir", help=f"Directory for run records (default {RUNS_DIR_ENV} or ~/.rumo-agent-runs).")
        return p

    cli_name = "Adapter name from agent_run.py list."
    run_id = "Recorded run ID from agent_run.py runs."
    executable = "Override the launcher path (default adapter lookup on PATH)."
    prompt = "Path to the UTF-8 brief (required)."
    timeout = "Seconds before stopping the turn (default no timeout)."
    turn_number = "Turn number (default latest turn)."
    turn_exit = "0 finished, 1 failed or cancelled, 2 refused, 3 timed out"
    launch_exit = "0 finished or launched with --detach, 1 failed or cancelled, 2 refused, 3 timed out"

    def add_render_options(p: argparse.ArgumentParser, *, required_cwd: bool = True) -> None:
        p.add_argument("cli", help=cli_name)
        p.add_argument("--cwd", required=required_cwd,
                       help="Working directory (required)." if required_cwd else "Working directory (default <cwd> placeholder).")
        p.add_argument("--access", required=True, choices=ACCESS_LEVELS,
                       help="Access level offered by the adapter (required).")
        p.add_argument("--model", help="Model ID. Uses the CLI default when omitted.")
        p.add_argument("--effort", help="Reasoning effort from the adapter. Uses the CLI default when omitted.")
        p.add_argument("--executable", help=executable if required_cwd else
                       "Show an explicit launcher path (default executable name from the adapter).")

    def add_headless_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--prompt-file", required=True, help=prompt)
        p.add_argument("--timeout", type=float, help=timeout)
        p.add_argument("--detach", action="store_true", help="Return when the turn launches (default wait for it to end).")
        p.add_argument("--window", action=argparse.BooleanOptionalAction, default=True,
                       help="Open a progress window (default on). Use --no-window to follow with watch.")

    command("list", "List adapters as JSON with their source, verification, access levels, and installation status.",
            "0 listed, 2 refused")

    p = command("show", "Print the commands the adapter would run as JSON without invoking the CLI.", "0 printed, 2 refused")
    add_render_options(p, required_cwd=False)

    p = command("check", "Check the CLI version and required flags using --version and --help.", "0 passed, 2 failed or refused")
    p.add_argument("cli", help=cli_name)
    p.add_argument("--executable", help=executable)

    p = command("start", "Create a run and send its first headless turn.", launch_exit)
    add_render_options(p)
    add_headless_options(p)

    p = command("open", "Start an interactive CLI in a terminal window the user can see and type into.",
                "0 interactive or closed normally, 1 failed or cancelled, 2 refused or host launch unconfirmed")
    add_render_options(p)
    p.add_argument("--prompt-file", required=True, help=prompt)
    p.add_argument("--report", help="New absolute report path to watch (default no report tracking). Requires --marker.")
    p.add_argument("--marker", action="append", help="Exact last nonempty line that signals report delivery. "
                                                  "Required with --report. Repeat for alternatives.")

    p = command("resume", "Send another headless turn to the recorded session with its saved settings.", launch_exit)
    p.add_argument("run_id", help=run_id)
    add_headless_options(p)

    p = command("watch", "Follow recorded progress until the turn ends.",
                "0 finished or no active runs, 1 failed or cancelled, 2 refused or stalled, 3 timed out, 130 interrupted")
    p.add_argument("run_id", nargs="?", help="Run to follow (default all active headless runs).")
    p.add_argument("--turn", type=int, help=f"{turn_number} Requires a run ID.")
    p.add_argument("--hold", action="store_true", help="Wait for Enter before closing the terminal (default off).")

    p = command("wait", "Print the run summary as JSON when the turn ends or delivers its report.",
                "0 finished or delivered, 1 failed or cancelled, 2 refused or stalled, 3 timed out, 130 interrupted")
    p.add_argument("run_id", help=run_id)
    p.add_argument("--turn", type=int, help=turn_number)

    p = command("runs", "List recorded runs as JSON, newest first.", "0 listed, 2 refused")
    p.add_argument("--active", action="store_true", help="Show only active runs (default all runs).")
    p.add_argument("--limit", type=int, default=20, help="Maximum rows (default %(default)s).")

    p = command("_host", "Internal command that hosts an interactive run opened by open.",
                "0 host handled CLI exit, 1 CLI failed to launch, 2 refused")
    p.add_argument("run_id", help=run_id)

    p = command("_turn", "Internal command that records one detached headless turn.", turn_exit)
    p.add_argument("run_id", help=run_id)
    p.add_argument("--kind", required=True, choices=("start", "resume"), help="Turn template to run (required).")
    p.add_argument("--prompt-file", required=True, help=prompt)
    p.add_argument("--timeout", type=float, help=timeout)

    p = command("status", "Print the latest run summary as JSON.", "0 printed, 2 refused")
    p.add_argument("run_id", help=run_id)

    p = command("cancel", "Stop the run's own process tree or mark a dead turn abandoned.", "0 recorded, 2 refused or stop failed")
    p.add_argument("run_id", help=run_id)

    p = command("record", "Append an acceptance decision or note to the run. File I/O diagnostics go to stderr on failure.",
                "0 recorded, 2 refused or record I/O failed")
    p.add_argument("run_id", help=run_id)
    p.add_argument("--outcome", required=True, choices=("accepted", "rejected", "transferred", "note"),
                   help="Decision to append (required).")
    p.add_argument("--note", default="", help="Text to attach to the decision (default empty).")

    args = parser.parse_args(argv)
    # Callers parse the JSON as UTF-8; on Windows a piped stdout would otherwise use the ANSI code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    commands = {
        "list": cmd_list, "show": cmd_show, "check": cmd_check, "start": cmd_start, "resume": cmd_resume,
        "status": cmd_status, "cancel": cmd_cancel, "record": cmd_record, "watch": cmd_watch, "_turn": cmd_turn,
        "wait": cmd_wait, "runs": cmd_runs, "open": cmd_open, "_host": cmd_host,
    }
    try:
        return commands[args.command](args)
    except (Refused, OSError, subprocess.TimeoutExpired) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        # Stopping a watch leaves the run alone; every other command keeps its interruption handling.
        if args.command not in ("watch", "wait"):
            raise
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
