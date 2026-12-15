# Install Speed Dial as a Claude Code PreToolUse hook

## 1. Install the package

```bash
cd /path/to/speed-dial
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# Edit .env: set FIREWORKS_API_KEY and SPEED_DIAL_TIER=ultrafast|standard
set -a && source .env && set +a
```

## 2. Register the hook

### Project scope (this repo only)

Writes `.claude/settings.json` in the Speed Dial repo (or merge manually from `config/claude-settings.snippet.json`):

```bash
./scripts/install-hook.sh project
```

### User scope (all projects)

Writes `~/.claude/settings.json`:

```bash
./scripts/install-hook.sh user
```

Both scopes use a PreToolUse command hook that runs `speed-dial` (or `python -m speed_dial`). The hook reads tool-call JSON on stdin and prints:

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny|allow|ask",
    "permissionDecisionReason": "..."
  }
}
```

## 3. Build / demo with Fireworks Nexus

Speed Dial is built with Nexus-connected Claude Code. For the demo session, connect Claude Code first so Nexus usage is visible on screen:

```bash
nexus login
nexus claude
# restart Claude Code, pick Nexus Auto in /model
nexus claude status
```

See [NEXUS.md](./NEXUS.md).

## 4. Smoke-test without Claude Code

```bash
printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":"/tmp","session_id":"s","transcript_path":"/tmp/t","tool_input":{"command":"rm -rf /tmp/x"}}' \
  | speed-dial
```

Expect `permissionDecision: "deny"`. Decisions append to `SPEED_DIAL_LATENCY_LOG` (default `./logs/latency.jsonl`).

## 5. Replay labeled traces

```bash
speed-dial replay --traces traces --tier standard -v
speed-dial replay --traces traces --compare --force-llm
```

`--compare` runs **ultra-fast** and **standard** side by side. `--force-llm` skips prefilter short-circuit so latency reflects the judge path (needed for the headline speed demo).
