#!/usr/bin/env bash
# Register Speed Dial as a Claude Code PreToolUse hook (skeleton).
# TODO: detect user vs project settings path on this machine and merge safely.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SNIPPET="$ROOT/config/claude-settings.snippet.json"

echo "Speed Dial install-hook (stub)"
echo "  repo:    $ROOT"
echo "  snippet: $SNIPPET"
echo
echo "Next steps (manual until this script is implemented):"
echo "  1. python -m venv .venv && source .venv/bin/activate"
echo "  2. pip install -e \"$ROOT\""
echo "  3. Merge hooks from the snippet into your Claude Code settings"
echo "  4. Ensure 'speed-dial' is on PATH (or point command at $ROOT/.venv/bin/speed-dial)"
echo "  5. cp \"$ROOT/.env.example\" \"$ROOT/.env\" and set FIREWORKS_API_KEY"
echo
echo "See AGENTS.md and PLAN.md."
