#!/usr/bin/env bash
# Register Speed Dial as a Claude Code PreToolUse hook (user or project scope).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCOPE="${1:-project}"
SNIPPET="$ROOT/config/claude-settings.snippet.json"

usage() {
  echo "Usage: $0 [project|user]"
  echo "  project (default) → $ROOT/.claude/settings.json"
  echo "  user              → \$HOME/.claude/settings.json"
}

case "$SCOPE" in
  -h|--help|help) usage; exit 0 ;;
  project|user) ;;
  *) echo "Unknown scope: $SCOPE" >&2; usage; exit 2 ;;
esac

if [[ "$SCOPE" == "user" ]]; then
  TARGET="${HOME}/.claude/settings.json"
else
  TARGET="$ROOT/.claude/settings.json"
fi

mkdir -p "$(dirname "$TARGET")"

# Prefer installed console script; fall back to python -m from this repo.
if command -v speed-dial >/dev/null 2>&1; then
  CMD="speed-dial"
elif [[ -x "$ROOT/.venv/bin/speed-dial" ]]; then
  CMD="$ROOT/.venv/bin/speed-dial"
else
  CMD="python -m speed_dial"
fi

python3 - "$TARGET" "$CMD" <<'PY'
import json, re, shlex, sys
from pathlib import Path

target = Path(sys.argv[1])
command = sys.argv[2]
hooks_block = {
    "PreToolUse": [
        {
            "matcher": "",
            "hooks": [{"type": "command", "command": command}],
        }
    ]
}

if target.is_file():
    data = json.loads(target.read_text(encoding="utf-8") or "{}")
    if not isinstance(data, dict):
        raise SystemExit(f"Refusing to overwrite non-object JSON at {target}")
else:
    data = {}

_PYTHON_RE = re.compile(r"python(\d+(\.\d+)*)?")

def is_speed_dial_hook(hook):
    """Recognize only valid, repo-documented Speed Dial command hooks.

    A hook must be a well-formed command hook — a dict with
    `type: "command"` and a non-empty string `command` (the shape the
    installer writes and every repo doc shows; `type` is not documented as
    optional anywhere in this repo) — AND match one of the documented
    invocations:

      - the console script, bare or via absolute path: `speed-dial`,
        `$ROOT/.venv/bin/speed-dial`
      - the module form: `python -m speed_dial` (any python executable)

    Anything else — look-alike commands, substrings inside larger commands,
    composite commands chained with shell operators/redirection/arguments
    (e.g. `python -m speed_dial && unrelated`), malformed shapes (missing or
    invalid type, missing command, non-dict), unparsable quoting, non-string
    commands — is NOT recognized and will be preserved untouched
    (conservative: never delete an unrelated or malformed hook).
    """
    if not isinstance(hook, dict):
        return False
    if hook.get("type") != "command":
        return False
    command = hook.get("command")
    if not isinstance(command, str) or not command.strip():
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    if not tokens:
        return False
    base = tokens[0].rsplit("/", 1)[-1]
    if len(tokens) == 1:
        return base == "speed-dial"
    if len(tokens) == 3 and tokens[1] == "-m" and tokens[2] == "speed_dial":
        return _PYTHON_RE.fullmatch(base) is not None
    return False

def strip_speed_dial(entry):
    """Return (new_entry, removed) from one PreToolUse matcher entry.

    new_entry is a copy with nested Speed Dial hooks removed; matcher and any
    other metadata are preserved. removed is True when at least one Speed Dial
    hook was dropped. An entry whose hooks were all Speed Dial is dropped
    entirely (returned as None). Malformed shapes — non-dict entries, or a
    hooks value that is not a list — are returned untouched so nothing
    unrelated is ever silently lost.
    """
    if not isinstance(entry, dict):
        return entry, False
    hooks = entry.get("hooks")
    if not isinstance(hooks, list):
        return entry, False
    kept = [h for h in hooks if not is_speed_dial_hook(h)]
    removed = len(kept) != len(hooks)
    if removed and not kept:
        return None, True
    new_entry = dict(entry)
    new_entry["hooks"] = kept
    return new_entry, removed

if "hooks" not in data:
    data["hooks"] = hooks_block
else:
    existing = data["hooks"]
    if existing is None:
        raise SystemExit(f"hooks key in {target} is null; merge manually")
    if not isinstance(existing, dict):
        raise SystemExit(f"hooks key in {target} is not an object; merge manually")
    if "PreToolUse" not in existing:
        pre = []
    else:
        pre = existing["PreToolUse"]
        if pre is None:
            raise SystemExit(f"hooks.PreToolUse in {target} is null; merge manually")
        if not isinstance(pre, list):
            raise SystemExit(f"hooks.PreToolUse in {target} is not a list; merge manually")
    # Preserve unrelated hooks (nested and whole entries); replace only Speed Dial.
    merged = []
    for entry in pre:
        new_entry, _removed = strip_speed_dial(entry)
        if new_entry is not None:
            merged.append(new_entry)
    merged.extend(hooks_block["PreToolUse"])
    existing["PreToolUse"] = merged

target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(f"Wrote PreToolUse hook → {target}")
print(f"command: {command}")
PY

echo
echo "Next:"
echo "  1. cp \"$ROOT/.env.example\" \"$ROOT/.env\"  # set FIREWORKS_API_KEY"
echo "  2. set -a && source \"$ROOT/.env\" && set +a   # or use direnv"
echo "  3. Restart Claude Code / start a new session"
echo "  4. Build with Nexus: nexus claude   # then pick Nexus Auto in /model"
echo "Snippet reference: $SNIPPET"
