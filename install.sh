#!/usr/bin/env sh
set -eu

REMOTE_URL="${RUMO_SKILLS_REMOTE:-https://github.com/rumoii/rumo-engineering-skills.git}"
REPO_PATH="${RUMO_SKILLS_REPO:-}"
PROFILES_REPO="${RUMO_SKILL_PROFILES_REPO:-}"
PROFILES_REPO_EXPLICIT=0
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
CLAUDE_HOME_DIR="${CLAUDE_HOME:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}}"
AGENTS_HOME_DIR="${AGENTS_HOME:-$HOME/.agents}"
CODEX_HOME_EXPLICIT=0
CLAUDE_HOME_EXPLICIT=0
AGENTS_HOME_EXPLICIT=0
[ -n "${CODEX_HOME:-}" ] && CODEX_HOME_EXPLICIT=1
[ -n "${CLAUDE_HOME:-${CLAUDE_CONFIG_DIR:-}}" ] && CLAUDE_HOME_EXPLICIT=1
[ -n "${AGENTS_HOME:-}" ] && AGENTS_HOME_EXPLICIT=1
RUN_PULL=1
DRY_RUN=0
REPLACE_FOREIGN_LINKS=0
BASELINE_MODE=refresh
BASELINE_FLAGS=0
BASELINE_MISSING=""
EXTRAS_REQUEST=""
REMOVE_EXTRAS_REQUEST=""
LIST_EXTRAS=0
UNINSTALL=0
ONLY_REQUEST=""
ONLY_EXPLICIT=0
PYTHON_OPTION=""
MINIMUM_PYTHON=3.11
CURRENT_STEP=""
COMPLETED_STEPS=""
PULL_COMPLETED=0

report_failure() {
  exit_status=$?
  if [ "$exit_status" -ne 0 ] && [ -n "$CURRENT_STEP" ]; then
    if [ -n "$COMPLETED_STEPS" ]; then printf 'Completed steps:\n%s\n' "$COMPLETED_STEPS" >&2
    else echo 'Completed steps: none' >&2
    fi
    printf 'Failed step: %s\n' "$CURRENT_STEP" >&2
  fi
  if [ "$exit_status" -ne 0 ] && [ "$PULL_COMPLETED" -eq 1 ]; then
    echo 'Repository pull completed, but installation did not finish; existing skill links may already serve updated content.' >&2
  fi
  exit "$exit_status"
}
trap report_failure EXIT

usage() {
  printf '%s\n' \
    'Usage: ./install.sh [options]' \
    '  --repo <path>        Local skills repository.' \
    '  --profiles-repo <p>  Optional private project profiles repository.' \
    '  --codex-home <path>  Codex home directory.' \
    '  --claude-home <path> Claude Code home directory.' \
    '  --agents-home <path> Shared agent skills home directory.' \
    '  --only <a,b>        Select clients: codex, claude, agents. Can be passed more than once.' \
    '  --python <path>     Try this interpreter first for baseline or profiles operations.' \
    '  --remote <url>       Clone URL used when the repository is absent.' \
    '  --extras <a,b>       Also install these optional skills.' \
    '  --remove-extras <a,b> Remove these optional skills.' \
    '  --list-extras        List optional skills without changing anything.' \
    '  --no-pull            Do not update an existing checkout.' \
    '  --dry-run            Print the plan without changing files or links.' \
    '  --replace-foreign-links  Replace same-name links from another repository.' \
    '  --baseline           Add the always-on baseline block to CLAUDE.md and AGENTS.md' \
    '                       of selected Claude Code and Codex homes.' \
    '  --remove-baseline    Remove that block.' \
    '  --uninstall          Remove the rumo-* links into this repository and the baseline' \
    '                       block from selected clients; keep the repository and profiles.'
}

need_value() {
  if [ "$#" -lt 2 ] || [ "${2#--}" != "$2" ]; then
    printf 'Missing value for %s; nothing was changed.\n' "$1" >&2
    usage >&2
    exit 1
  fi
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --repo) need_value "$@"; REPO_PATH="$2"; shift 2 ;;
    --profiles-repo) need_value "$@"; PROFILES_REPO="$2"; PROFILES_REPO_EXPLICIT=1; shift 2 ;;
    --codex-home) need_value "$@"; CODEX_HOME_DIR="$2"; CODEX_HOME_EXPLICIT=1; shift 2 ;;
    --claude-home) need_value "$@"; CLAUDE_HOME_DIR="$2"; CLAUDE_HOME_EXPLICIT=1; shift 2 ;;
    --agents-home) need_value "$@"; AGENTS_HOME_DIR="$2"; AGENTS_HOME_EXPLICIT=1; shift 2 ;;
    --only) need_value "$@"; ONLY_REQUEST="$ONLY_REQUEST,$2"; ONLY_EXPLICIT=1; shift 2 ;;
    --python) need_value "$@"; PYTHON_OPTION="$2"; shift 2 ;;
    --remote) need_value "$@"; REMOTE_URL="$2"; shift 2 ;;
    --extras) need_value "$@"; EXTRAS_REQUEST="$EXTRAS_REQUEST,$2"; shift 2 ;;
    --remove-extras) need_value "$@"; REMOVE_EXTRAS_REQUEST="$REMOVE_EXTRAS_REQUEST,$2"; shift 2 ;;
    --list-extras) LIST_EXTRAS=1; shift ;;
    --no-pull) RUN_PULL=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --replace-foreign-links) REPLACE_FOREIGN_LINKS=1; shift ;;
    --baseline) BASELINE_MODE=install; BASELINE_FLAGS=$((BASELINE_FLAGS + 1)); shift ;;
    --remove-baseline) BASELINE_MODE=remove; BASELINE_FLAGS=$((BASELINE_FLAGS + 1)); shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'Unknown option: %s\n' "$1" >&2; usage >&2; exit 1 ;;
  esac
done

run_step() {
  CURRENT_STEP=$1
  shift
  "$@"
  if [ "$DRY_RUN" -eq 0 ]; then
    COMPLETED_STEPS="$COMPLETED_STEPS$NEWLINE  $CURRENT_STEP"
    COMPLETED_STEPS=${COMPLETED_STEPS#"$NEWLINE"}
  fi
  CURRENT_STEP=""
}

sync_baseline() {
  baseline_target=$1
  set -- "$BASELINE_SCRIPT" --target "$baseline_target" "--$BASELINE_MODE"
  if [ "$DRY_RUN" -eq 1 ]; then set -- "$@" --dry-run; fi
  action=$("$PYTHON_PATH" "$@") || {
    echo "Baseline block update failed for $baseline_target." >&2
    return 1
  }
  case "$action" in
    added|updated|removed)
      if [ "$DRY_RUN" -eq 1 ]; then echo "Would update baseline ($action): $baseline_target"
      else echo "Baseline ($action): $baseline_target"
      fi ;;
    absent|unchanged) ;;
    *) echo "Baseline block update failed for $baseline_target." >&2; return 1 ;;
  esac
}

sync_profiles_repo() {
  # Reuse the helper's config reader and writer paths, skipping an identical configuration.
  "$PYTHON_PATH" -B -c '
import runpy
import sys

script, profiles = sys.argv[1:]
helper = runpy.run_path(script)
try:
    if helper["read_profiles_repo"]() == helper["validate_profiles_repo"](profiles):
        sys.exit(0)
except (ValueError, OSError, RuntimeError):
    pass
sys.argv = [script, "--profiles-repo", profiles]
sys.exit(helper["main"]())
' "$config_script" "$PROFILES_REPO"
}

is_store_stub() {
  case "$(printf '%s' "$1" | tr '\\[:upper:]' '/[:lower:]')" in
    */windowsapps/*) return 0 ;;
  esac
  return 1
}

probe_python() {
  candidate_path=$1
  if is_store_stub "$candidate_path"; then printf '%s\n' 'Microsoft Store stub (WindowsApps)'; return 1; fi
  if [ ! -f "$candidate_path" ] || [ ! -x "$candidate_path" ]; then printf '%s\n' 'file not found or not executable'; return 1; fi

  # A file lets the probe time out even if a broken wrapper leaves its stdout open.
  probe_file=$(mktemp "${TMPDIR:-/tmp}/rumo-python-probe.XXXXXX") || { echo 'could not create probe output file'; return 1; }
  "$candidate_path" -E -S -c "import sys; sys.stdout.buffer.write(('%d.%d\n%s\n' % (sys.version_info[0], sys.version_info[1], sys.executable)).encode('utf-8'))" >"$probe_file" 2>/dev/null &
  probe_pid=$!
  (
    sleep 3 &
    sleep_pid=$!
    trap 'kill "$sleep_pid" 2>/dev/null || :; exit' TERM
    wait "$sleep_pid" || exit
    kill -KILL "$probe_pid" 2>/dev/null || :
  ) >/dev/null 2>&1 &
  watchdog_pid=$!
  probe_status=0
  wait "$probe_pid" 2>/dev/null || probe_status=$?
  kill "$watchdog_pid" 2>/dev/null || :
  wait "$watchdog_pid" 2>/dev/null || :
  probe_output=$(cat "$probe_file")
  rm -f "$probe_file"

  if [ "$probe_status" -gt 128 ]; then echo 'probe timed out after 3 seconds or was killed'; return 1; fi
  if [ "$probe_status" -ne 0 ]; then echo "probe exited with code $probe_status"; return 1; fi
  version=${probe_output%%"$NEWLINE"*}
  executable=${probe_output#*"$NEWLINE"}
  # The executable may be a Windows path when invoked from Git Bash.
  case "$executable" in
    [A-Za-z]:*) if command -v cygpath >/dev/null 2>&1; then executable=$(cygpath -u "$executable"); fi ;;
  esac
  if is_store_stub "$executable"; then echo 'reported a Microsoft Store stub (WindowsApps)'; return 1; fi
  case "$executable" in
    /*) if [ ! -x "$executable" ]; then echo 'probe did not report an existing absolute executable path'; return 1; fi ;;
    *) echo 'probe did not report an existing absolute executable path'; return 1 ;;
  esac
  major=${version%%.*}
  minor=${version#*.}
  case "$major:$minor" in
    :*|*:|*:*:*|*[!0-9:]*) echo 'probe did not report a Python version and executable'; return 1 ;;
  esac
  if [ "$major" -lt "${MINIMUM_PYTHON%.*}" ] ||
    { [ "$major" -eq "${MINIMUM_PYTHON%.*}" ] && [ "$minor" -lt "${MINIMUM_PYTHON#*.}" ]; }; then
    echo "Python $version is below $MINIMUM_PYTHON"
    return 1
  fi
  printf '%s\n' "$executable"
}

resolve_python() {
  failures=""
  if [ -n "$PYTHON_OPTION" ]; then
    case "$PYTHON_OPTION" in
      /*) candidate="$PYTHON_OPTION" ;;
      *) candidate="$(pwd -P)/$PYTHON_OPTION" ;;
    esac
    if PYTHON_PATH=$(probe_python "$candidate"); then return 0; fi
    failures="  --python ($PYTHON_OPTION): $PYTHON_PATH$NEWLINE"
  fi
  for python_name in python3 python; do
    remaining_path=${PATH:-}
    found_candidate=0
    while :; do
      directory=${remaining_path%%:*}
      candidate="${directory:-.}/$python_name"
      if [ -f "$candidate" ] && [ -x "$candidate" ]; then
        found_candidate=1
        if PYTHON_PATH=$(probe_python "$candidate"); then return 0; fi
        failures="$failures  $python_name ($candidate): $PYTHON_PATH$NEWLINE"
      fi
      case "$remaining_path" in
        *:*) remaining_path=${remaining_path#*:} ;;
        *) break ;;
      esac
    done
    if [ "$found_candidate" -eq 0 ]; then failures="$failures  $python_name: not found on PATH$NEWLINE"; fi
  done
  printf 'Python %s or later is required for the requested baseline or profiles operation.\n%s' "$MINIMUM_PYTHON" "$failures" >&2
  echo 'Pass --python <path> to a working interpreter. Nothing was changed.' >&2
  return 1
}

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
[ -n "$REPO_PATH" ] || { [ -d "$SCRIPT_DIR/skills" ] && REPO_PATH="$SCRIPT_DIR" || REPO_PATH="$HOME/.rumo-engineering-skills"; }

split_names() {
  printf '%s\n' "$1" | tr ',' '\n' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d'
}

list_contains() {
  [ -n "$1" ] && printf '%s\n' "$1" | grep -Fxq -- "$2"
}

NEWLINE='
'

# Names are newline-separated; iterate line by line so a name with inner
# whitespace stays one (invalid) name instead of splitting into valid ones.
check_extra_names() {
  set -f
  saved_ifs=$IFS
  IFS=$NEWLINE
  for name in $EXTRA_NAMES $REMOVE_EXTRA_NAMES; do
    case "$name" in
      *[[:space:]]*|rumo-*/*|rumo-*\\*) known=0 ;;
      rumo-*) if [ -d "$REPO_PATH/extras/$name" ]; then known=1; else known=0; fi ;;
      *) known=0 ;;
    esac
    if [ "$known" -eq 0 ]; then
      echo "Unknown optional skill: $name. Run with --list-extras to see available names; nothing was changed." >&2
      exit 1
    fi
  done
  IFS=$saved_ifs
  set +f
}

EXTRA_NAMES=$(split_names "$EXTRAS_REQUEST")
REMOVE_EXTRA_NAMES=$(split_names "$REMOVE_EXTRAS_REQUEST")
ONLY_NAMES=$(split_names "$ONLY_REQUEST" | tr '[:upper:]' '[:lower:]')
if [ "$ONLY_EXPLICIT" -eq 1 ] && [ -z "$ONLY_NAMES" ]; then
  echo '--only requires at least one client: codex, claude, agents.' >&2
  exit 1
fi
set -f
saved_ifs=$IFS
IFS=$NEWLINE
for name in $ONLY_NAMES; do
  case "$name" in
    codex|claude|agents) ;;
    *) echo "Unknown client for --only: $name. Choose codex, claude, or agents." >&2; exit 1 ;;
  esac
done
for name in $EXTRA_NAMES; do
  if list_contains "$REMOVE_EXTRA_NAMES" "$name"; then
    echo "$name was passed to both --extras and --remove-extras; nothing was changed." >&2
    exit 1
  fi
done
IFS=$saved_ifs
set +f
if [ "$BASELINE_FLAGS" -gt 1 ]; then
  echo '--baseline and --remove-baseline cannot be combined; nothing was changed.' >&2
  exit 1
fi
if [ "$UNINSTALL" -eq 1 ] && { [ -n "$EXTRA_NAMES$REMOVE_EXTRA_NAMES" ] || [ "$BASELINE_FLAGS" -gt 0 ] || [ "$PROFILES_REPO_EXPLICIT" -eq 1 ] || [ "$REPLACE_FOREIGN_LINKS" -eq 1 ] || [ "$LIST_EXTRAS" -eq 1 ]; }; then
  echo '--uninstall cannot be combined with options that install or configure skills; nothing was changed.' >&2
  exit 1
fi
if [ "$LIST_EXTRAS" -eq 1 ]; then
  [ -d "$REPO_PATH/skills" ] || { echo "Skills repository not found: $REPO_PATH. Install once before listing optional skills." >&2; exit 1; }
  found=0
  for extra_dir in "$REPO_PATH"/extras/rumo-*; do
    [ -d "$extra_dir" ] || continue
    if [ "$found" -eq 0 ]; then echo 'Optional skills (install with --extras <name>[,<name>]):'; found=1; fi
    description=$(sed -n 's/^description:[[:space:]]*//p' "$extra_dir/SKILL.md" | head -n 1 | sed -e 's/^"//' -e 's/"$//' -e 's/\. .*/./')
    printf '  %s  %s\n' "$(basename "$extra_dir")" "$description"
  done
  [ "$found" -eq 1 ] || echo "No optional skills are available in $REPO_PATH."
  exit 0
fi

resolve_link_target() {
  target=$(readlink "$1") || return 1
  case "$target" in
    /*) absolute_path "$target" ;;
    *) absolute_path "$(dirname "$1")/$target" ;;
  esac
}

is_owned_target() {
  case "$1" in
    "$REPO_PATH"/skills/*|"$REPO_PATH"/extras/*) return 0 ;;
  esac
  return 1
}

claude_plugin_installed() {
  registry="$CLAUDE_HOME_DIR/plugins/installed_plugins.json"
  [ -f "$registry" ] || return 1
  # Read the plugins object in Claude's JSON registry without requiring jq or Python.
  awk -v key="\"$CLAUDE_PLUGIN_ID\"" '
    function advance() {
      sub(/^[[:space:]]+/, "", json)
      token = ""
      if (match(json, /^("([^"\\[:cntrl:]]|\\.)*"|[][{}:,]|true|false|null|-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?)/)) {
        token = substr(json, 1, RLENGTH)
        json = substr(json, RLENGTH + 1)
      }
    }
    function value(context, member, child) {
      if (token == "{") {
        advance()
        if (token != "}") {
          while (1) {
            if (token !~ /^"/) exit 1
            member = token
            advance()
            if (token != ":") exit 1
            advance()
            child = (context == "root" && member == "\"plugins\"" ? "plugins" :
                     context == "plugins" && member == key ? "plugin" : "")
            value(child)
            if (token != ",") break
            advance()
          }
        }
        if (token != "}") exit 1
      } else if (token == "[") {
        advance()
        if (context == "plugin" && token == "{") installed = 1
        if (token != "]") {
          while (1) {
            value("")
            if (token != ",") break
            advance()
          }
        }
        if (token != "]") exit 1
      } else if (token !~ /^("|-?[0-9]|true$|false$|null$)/) exit 1
      advance()
    }
    { json = json $0 "\n" }
    END {
      sub(/^\357\273\277/, "", json)
      advance()
      if (token != "{") exit 1
      value("root")
      exit !(installed && token == "" && json == "")
    }' "$registry"
}

quote_shell_path() {
  printf "'"
  printf '%s' "$1" | sed "s/'/'\\\\''/g"
  printf "'"
}

# Print default skills, requested extras, and extras this checkout already installed here.
desired_sources() {
  skills_dir="$1"
  found_default=0
  for skill_dir in "$REPO_PATH"/skills/rumo-*; do
    case "$skill_dir" in *"$NEWLINE"*) echo 'Installer paths must not contain newlines.' >&2; return 1 ;; esac
    if [ -e "$skill_dir" ] || [ -L "$skill_dir" ]; then
      found_default=1
      printf '%s\n' "$skill_dir"
    fi
  done
  if [ "$found_default" -eq 0 ]; then
    echo "No default skill directories found in $REPO_PATH/skills." >&2
    return 1
  fi
  selected="$EXTRA_NAMES"
  for link_path in "$skills_dir"/rumo-*; do
    [ -L "$link_path" ] || continue
    name=$(basename "$link_path")
    target=$(resolve_link_target "$link_path")
    case "$target" in
      "$REPO_PATH"/extras/*)
        if [ -d "$REPO_PATH/extras/$name" ]; then
          selected="$selected
$name"
        fi
        ;;
    esac
  done
  printf '%s\n' "$selected" | sed '/^$/d' | sort -u | while IFS= read -r name; do
    if ! list_contains "$REMOVE_EXTRA_NAMES" "$name"; then
      printf '%s\n' "$REPO_PATH/extras/$name"
    fi
  done
}

removal_notice() {
  name="$1"
  if list_contains "$REMOVE_EXTRA_NAMES" "$name"; then
    echo "Removed optional skill $name."
    return 0
  fi
  if [ -d "$REPO_PATH/extras/$name" ]; then
    echo "$name is optional now; reinstall it with --extras $name."
    return 0
  fi
  echo "Removed stale link $name."
}

check_selected_skill() {
  if [ ! -d "$1" ]; then echo "Selected skill directory not found: $1" >&2; return 1; fi
  skill_file="$1/SKILL.md"
  if [ ! -f "$skill_file" ]; then echo "Selected skill file not found: $skill_file" >&2; return 1; fi
  if ! awk -v name="$2" '
    { sub(/\r$/, "") }
    NR == 1 { sub(/^\357\273\277/, ""); if ($0 != "---") exit; next }
    $0 == "---" { closed = 1; exit }
    /^name:/ {
      names++
      sub(/^name:[[:space:]]*/, "")
      sub(/[[:space:]]+$/, "")
      quote = substr($0, 1, 1)
      if ((quote == "\"" || quote == sprintf("%c", 39)) && substr($0, length($0)) == quote) {
        $0 = substr($0, 2, length($0) - 2)
      }
      actual = $0
    }
    END { exit !(closed && names == 1 && actual == name) }
  ' "$skill_file"; then
    echo "Expected frontmatter name '$2' in $skill_file." >&2
    return 1
  fi
}

# Four lines per record keep spaces and quotes literal. A client record starts each group.
plan_record() {
  for field do
    case "$field" in
      *"$NEWLINE"*) echo 'Installer paths must not contain newlines.' >&2; return 1 ;;
    esac
  done
  printf '%s\n' "$@"
}

plan_links() (
  skills_dir="$1"
  desired_names=""
  plan_record client "$skills_dir" - - || exit 1
  if [ "$UNINSTALL" -eq 0 ]; then
    desired=$(desired_sources "$skills_dir") || exit 1
    while IFS= read -r source_dir; do
      [ -n "$source_dir" ] || continue
      name=${source_dir##*/}
      check_selected_skill "$source_dir" "$name" || exit 1
      desired_names="$desired_names$NEWLINE$name"
      link_path="$skills_dir/$name"
      if [ -L "$link_path" ]; then
        target=$(resolve_link_target "$link_path") || exit 1
        expected=$(absolute_path "$source_dir") || exit 1
        if [ "$target" = "$expected" ]; then plan_record unchanged "$link_path" "$source_dir" "$target" || exit 1
        elif is_owned_target "$target" || [ "$REPLACE_FOREIGN_LINKS" -eq 1 ]; then
          plan_record updated "$link_path" "$source_dir" "$target" || exit 1
        else
          echo "Skill link preflight failed; no links were changed: $link_path points to $target (expected $source_dir); use --replace-foreign-links to replace it." >&2
          exit 1
        fi
      elif [ -e "$link_path" ]; then
        echo "Skill link preflight failed; no links were changed: $link_path exists as a real file or directory; move or rename it, then rerun." >&2
        exit 1
      else
        plan_record created "$link_path" "$source_dir" - || exit 1
      fi
    done <<EOF
$desired
EOF
  fi
  for link_path in "$skills_dir"/rumo-*; do
    [ -L "$link_path" ] || continue
    if list_contains "$desired_names" "${link_path##*/}"; then continue; fi
    target=$(resolve_link_target "$link_path") || exit 1
    if is_owned_target "$target"; then
      plan_record removed "$link_path" - "$target" || exit 1
    fi
  done
)

show_link_counts() {
  printf 'Skill links in %s: created=%s, updated=%s, unchanged=%s, removed=%s\n' \
    "$plan_client" "$created" "$updated" "$unchanged" "$removed"
}

show_plan() {
  plan_client=""
  while IFS= read -r operation && IFS= read -r link && IFS= read -r source && IFS= read -r previous; do
    case "$operation" in
      client)
        if [ -n "$plan_client" ]; then show_link_counts; fi
        plan_client=$link
        if [ "$UNINSTALL" -eq 0 ] && [ ! -d "$link" ]; then printf 'Plan: create skills directory %s\n' "$link"; fi
        created=0 updated=0 unchanged=0 removed=0 ;;
      created)
        created=$((created + 1))
        printf 'Plan: create %s -> %s\n' "$link" "$source" ;;
      updated)
        updated=$((updated + 1))
        printf 'Plan: update %s -> %s\n' "$link" "$source" ;;
      unchanged) unchanged=$((unchanged + 1)) ;;
      removed)
        removed=$((removed + 1))
        printf 'Plan: remove %s\n' "$link" ;;
    esac
  done <<EOF
$LINK_PLAN
EOF
  if [ -n "$plan_client" ]; then show_link_counts; fi
}

remove_planned_link() {
  if [ ! -L "$1" ] || [ "$(resolve_link_target "$1")" != "$2" ]; then
    echo "Skill path changed since planning: $1. Rerun to see the new plan." >&2
    return 1
  fi
  rm "$1"
}

create_planned_link() {
  if [ -e "$1" ] || [ -L "$1" ]; then
    echo "Skill path changed since planning: $1. Rerun to see the new plan." >&2
    return 1
  fi
  ln -s "$2" "$1"
}

apply_plan() {
  while IFS= read -r operation && IFS= read -r link && IFS= read -r source && IFS= read -r previous; do
    case "$operation" in
      client)
        if [ "$UNINSTALL" -eq 0 ] && [ ! -d "$link" ]; then
          run_step "Create skills directory: $link" mkdir -p "$link"
        fi ;;
      updated|removed)
        run_step "Remove link: $link" remove_planned_link "$link" "$previous"
        if [ "$operation" = updated ]; then run_step "Create link: $link" create_planned_link "$link" "$source"
        elif [ "$UNINSTALL" -eq 0 ]; then removal_notice "${link##*/}"
        fi ;;
      created) run_step "Create link: $link" create_planned_link "$link" "$source" ;;
    esac
  done <<EOF
$LINK_PLAN
EOF
}

plan_baseline() {
  instruction=$1
  skip_hint=$2
  if [ "$BASELINE_FLAGS" -gt 0 ]; then
    BASELINE_WORK="$BASELINE_WORK$NEWLINE$instruction"
  elif [ -f "$instruction" ]; then
    if grep -Fq -e '<!-- rumo-engineering-skills:baseline:start -->' \
      -e '<!-- rumo-engineering-skills:baseline:end -->' "$instruction"; then
      BASELINE_WORK="$BASELINE_WORK$NEWLINE$instruction"
      return
    elif [ "$?" -ne 1 ]; then
      echo "Could not read baseline markers in $instruction." >&2
      exit 1
    fi
  fi
  if [ "$BASELINE_MODE" = refresh ] && [ "$skip_hint" -eq 0 ]; then
    BASELINE_MISSING="${BASELINE_MISSING:+$BASELINE_MISSING, }$instruction"
  fi
}

absolute_path() (
  case "$1" in
    /*) path=$1 ;;
    *) path="$(pwd -P)/$1" ;;
  esac
  if [ -d "$path" ]; then CDPATH= cd -- "$path" && pwd -P
  else
    # Normalize relative components even for stale links whose targets disappeared.
    path=${path%/}
    parent=$(absolute_path "${path%/*}/") || exit 1
    case "${path##*/}" in
      ..) ancestor=${parent%/*}; printf '%s\n' "${ancestor:-/}" ;;
      .|'') printf '%s\n' "$parent" ;;
      *) printf '%s/%s\n' "${parent%/}" "${path##*/}" ;;
    esac
  fi
)

SYNC_CODEX=0
SYNC_CLAUDE=0
SYNC_AGENTS=0
if [ "$ONLY_EXPLICIT" -eq 1 ]; then
  if list_contains "$ONLY_NAMES" codex; then SYNC_CODEX=1; fi
  if list_contains "$ONLY_NAMES" claude; then SYNC_CLAUDE=1; fi
  if list_contains "$ONLY_NAMES" agents; then SYNC_AGENTS=1; fi
else
  if [ "$CODEX_HOME_EXPLICIT" -eq 1 ] || command -v codex >/dev/null 2>&1 || [ -d "$CODEX_HOME_DIR" ]; then SYNC_CODEX=1; fi
  if [ "$CLAUDE_HOME_EXPLICIT" -eq 1 ] || command -v claude >/dev/null 2>&1 || [ -d "$CLAUDE_HOME_DIR" ]; then SYNC_CLAUDE=1; fi
  if [ "$AGENTS_HOME_EXPLICIT" -eq 1 ] || [ -d "$AGENTS_HOME_DIR" ] || command -v grok >/dev/null 2>&1 || [ -d "$HOME/.grok" ]; then SYNC_AGENTS=1; fi
fi
if [ "$SYNC_CODEX" -eq 0 ] && [ "$SYNC_CLAUDE" -eq 0 ] && [ "$SYNC_AGENTS" -eq 0 ]; then
  if [ "$UNINSTALL" -eq 1 ]; then echo 'No supported agent client was detected; nothing to uninstall.'; exit 0; fi
  echo 'No supported agent client was detected; no links were changed. Pass --only, --codex-home, --claude-home, or --agents-home to choose a target explicitly.' >&2
  exit 1
fi

REPO_PATH=$(absolute_path "$REPO_PATH")
CODEX_HOME_DIR=$(absolute_path "$CODEX_HOME_DIR")
CLAUDE_HOME_DIR=$(absolute_path "$CLAUDE_HOME_DIR")
AGENTS_HOME_DIR=$(absolute_path "$AGENTS_HOME_DIR")
CLAUDE_PLUGIN_ID=rumo-engineering-skills@rumo-engineering-skills
SKIP_CLAUDE_LINKS=0
if [ "$UNINSTALL" -eq 0 ] && [ "$SYNC_CLAUDE" -eq 1 ] && claude_plugin_installed; then
  SKIP_CLAUDE_LINKS=1
fi
if [ "$UNINSTALL" -eq 1 ]; then BASELINE_MODE=remove; fi
BASELINE_SCRIPT="$REPO_PATH/skills/rumo-coding-guidelines/scripts/baseline_block.py"
BASELINE_WORK=""
BASELINE_LEFT_IN_PLACE=""
if [ "$SYNC_CODEX" -eq 1 ]; then plan_baseline "$CODEX_HOME_DIR/AGENTS.md" 0; fi
if [ "$SYNC_CLAUDE" -eq 1 ]; then plan_baseline "$CLAUDE_HOME_DIR/CLAUDE.md" "$SKIP_CLAUDE_LINKS"; fi
if [ "$UNINSTALL" -eq 1 ] && [ -n "$BASELINE_WORK" ] && [ ! -f "$BASELINE_SCRIPT" ]; then
  if [ "$DRY_RUN" -eq 1 ]; then
    printf 'Baseline helper not found: %s. Remove the baseline block by hand from:\n%s\n' "$BASELINE_SCRIPT" "${BASELINE_WORK#"$NEWLINE"}"
  else
    printf 'Baseline helper not found: %s.\n' "$BASELINE_SCRIPT"
  fi
  BASELINE_LEFT_IN_PLACE="$BASELINE_WORK"
  BASELINE_WORK=""
fi
if [ "$PROFILES_REPO_EXPLICIT" -eq 1 ] || [ -n "$BASELINE_WORK" ]; then resolve_python; fi

# Preserve the checkout update order. Uninstall also works without Git or the checkout.
if [ "$UNINSTALL" -eq 0 ]; then
  command -v git >/dev/null 2>&1 || {
    echo 'Git is required. Install it (macOS: xcode-select --install; Linux: your package manager; Windows: winget install --id Git.Git), then rerun. Nothing was changed.' >&2
    exit 1
  }
  if [ -d "$REPO_PATH/skills" ]; then check_extra_names; fi
  if [ -e "$REPO_PATH/.git" ]; then
    if [ "$RUN_PULL" -ne 0 ]; then
      if [ "$DRY_RUN" -eq 1 ]; then printf '+ git -C %s pull --ff-only\n' "$REPO_PATH"
      else
        run_step "git pull --ff-only: $REPO_PATH" git -C "$REPO_PATH" pull --ff-only
        PULL_COMPLETED=1
      fi
    fi
  elif [ ! -d "$REPO_PATH/skills" ]; then
    repo_parent=$(dirname "$REPO_PATH")
    if [ "$DRY_RUN" -eq 1 ]; then
      printf '+ mkdir -p %s\n+ git clone %s %s\n' "$repo_parent" "$REMOTE_URL" "$REPO_PATH"
      echo 'Dry-run stopped after previewing clone.'
      exit 0
    fi
    if [ ! -d "$repo_parent" ]; then run_step "Create repository parent directory: $repo_parent" mkdir -p "$repo_parent"; fi
    run_step "git clone: $REPO_PATH" git clone "$REMOTE_URL" "$REPO_PATH"
    REPO_PATH=$(absolute_path "$REPO_PATH")
    BASELINE_SCRIPT="$REPO_PATH/skills/rumo-coding-guidelines/scripts/baseline_block.py"
  fi
  CURRENT_STEP="Check selected skills and plan link changes"
  if [ ! -d "$REPO_PATH/skills" ]; then echo "Skills directory not found: $REPO_PATH/skills" >&2; exit 1; fi
  if [ -n "$BASELINE_WORK" ] && [ ! -f "$BASELINE_SCRIPT" ]; then
    echo "Baseline helper not found: $BASELINE_SCRIPT; no skill links were changed." >&2
    exit 1
  fi
  check_extra_names
fi

if [ "$SKIP_CLAUDE_LINKS" -eq 1 ]; then
  echo "Claude Code already has $CLAUDE_PLUGIN_ID installed as a plugin; skipping Claude Code skill links."
  for link in "$CLAUDE_HOME_DIR"/skills/rumo-*; do
    if [ -L "$link" ] && is_owned_target "$(resolve_link_target "$link")"; then
      printf 'Existing installer links duplicate the plugin. Remove them with: sh %s --repo %s --claude-home %s --only claude --uninstall\n' \
        "$(quote_shell_path "$SCRIPT_DIR/install.sh")" "$(quote_shell_path "$REPO_PATH")" "$(quote_shell_path "$CLAUDE_HOME_DIR")"
      break
    fi
  done
fi

CURRENT_STEP="Check selected skills and plan link changes"
LINK_PLAN=""
PLANNED_CLIENTS=""
for client in codex claude agents; do
  case "$client" in
    codex) if [ "$SYNC_CODEX" -eq 0 ]; then continue; fi; client_home=$CODEX_HOME_DIR ;;
    claude) if [ "$SYNC_CLAUDE" -eq 0 ] || [ "$SKIP_CLAUDE_LINKS" -eq 1 ]; then continue; fi; client_home=$CLAUDE_HOME_DIR ;;
    agents) if [ "$SYNC_AGENTS" -eq 0 ]; then continue; fi; client_home=$AGENTS_HOME_DIR ;;
  esac
  skills_directory="$client_home/skills"
  if list_contains "$PLANNED_CLIENTS" "$skills_directory"; then continue; fi
  client_plan=$(plan_links "$skills_directory")
  LINK_PLAN="${LINK_PLAN:+$LINK_PLAN$NEWLINE}$client_plan"
  PLANNED_CLIENTS="$PLANNED_CLIENTS$NEWLINE$skills_directory"
done
CURRENT_STEP=""

if [ "$PROFILES_REPO_EXPLICIT" -eq 1 ]; then
  config_script="$REPO_PATH/skills/rumo-project-profile/scripts/profile_config.py"
  run_step "Validate profiles repository: $PROFILES_REPO" "$PYTHON_PATH" "$config_script" --profiles-repo "$PROFILES_REPO" --dry-run
fi
show_plan
if [ "$DRY_RUN" -eq 0 ]; then
  if [ "$PROFILES_REPO_EXPLICIT" -eq 1 ]; then
    run_step "Configure profiles repository: $PROFILES_REPO" sync_profiles_repo
  fi
  apply_plan
fi

if [ "$UNINSTALL" -eq 0 ] && [ "$ONLY_EXPLICIT" -eq 0 ]; then
  if [ "$SYNC_CODEX" -eq 0 ]; then echo 'Codex was not detected; skipping.'; fi
  if [ "$SYNC_CLAUDE" -eq 0 ]; then echo 'Claude Code was not detected; skipping.'; fi
  if [ "$SYNC_AGENTS" -eq 0 ]; then echo 'A shared agent client was not detected; skipping.'; fi
fi
while IFS= read -r instruction; do
  if [ -n "$instruction" ]; then run_step "Baseline $BASELINE_MODE: $instruction" sync_baseline "$instruction"; fi
done <<EOF
$BASELINE_WORK
EOF

if [ "$DRY_RUN" -eq 1 ]; then
  echo 'Dry run finished; nothing was changed.'
  exit 0
fi
if [ "$UNINSTALL" -eq 1 ]; then
  if [ -n "$BASELINE_LEFT_IN_PLACE" ]; then
    paths=""
    while IFS= read -r instruction; do
      if [ -n "$instruction" ]; then paths="${paths:+$paths, }$instruction"; fi
    done <<EOF
$BASELINE_LEFT_IN_PLACE
EOF
    printf 'The baseline block in %s was left in place and must be removed by hand.\n' "$paths"
    exit 1
  fi
  echo 'Rumo skills uninstalled.'
  echo "Kept: the repository at $REPO_PATH, ~/.rumo-engineering-skills/config.json, and any project profiles. Delete them by hand if you no longer need them."
  exit 0
fi
echo "Rumo skills installed from $REPO_PATH"
if [ "$REPO_PATH" != "$SCRIPT_DIR" ]; then
  echo "Recommended: set RUMO_SKILLS_REPO=$REPO_PATH so later runs from another copy of this script use the same checkout."
fi
if [ -n "$PROFILES_REPO" ]; then echo "Project profiles: $PROFILES_REPO"; fi
if [ -n "$BASELINE_MISSING" ]; then
  echo "Optional: rerun with --baseline to keep the core rules always on in $BASELINE_MISSING; see README."
fi
if [ "$BASELINE_MODE" = install ] && [ "$SYNC_AGENTS" -eq 1 ]; then
  echo 'Clients reading only the shared agents directory have no user-level instruction file here; paste skills/rumo-coding-guidelines/references/agents-snippet.md into their instructions by hand.'
fi
echo 'Next: start a new session in your agent client; the installed skills load automatically.'
