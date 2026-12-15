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
import json, sys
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

existing = data.get("hooks")
if existing is None:
    data["hooks"] = hooks_block
elif isinstance(existing, dict):
    existing["PreToolUse"] = hooks_block["PreToolUse"]
    data["hooks"] = existing
else:
    raise SystemExit(f"hooks key in {target} is not an object; merge manually")

target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(f"Wrote PreToolUse hook → {target}")
print(f"command: {command}")
PY

echo
echo "Next:"
echo "  1. cp \"$ROOT/.env.example\" \"$ROOT/.env\"  # set FIREWORKS_API_KEY"
echo "  2. export \$(grep -v '^#' \"$ROOT/.env\" | xargs)   # or use direnv"
echo "  3. Restart Claude Code / start a new session"
echo "  4. Build with Nexus: nexus claude   # then pick Nexus Auto in /model"
echo "Snippet reference: $SNIPPET"
