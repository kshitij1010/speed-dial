# Agent instructions — Speed Dial

Instructions for coding agents (Claude Code via Fireworks Nexus, Cursor, etc.) working in this repository.

## What this repo is

**Speed Dial** is a Claude Code **PreToolUse** hook that judges pending tool calls with a fast Fireworks model and blocks dangerous ones before they run. Fireworks Ultra-fast Buildathon Indie entry. Prefer small, testable diffs. Do not expand scope past the cut line in [PLAN.md](./PLAN.md).

## Architecture

```
Claude Code
    │  PreToolUse: tool call JSON on stdin
    ▼
speed_dial.hook / cli    # parse stdin → judge → decision JSON on stdout (exit 0)
    │
    ├─ speed_dial.prefilter  # optional deterministic obvious-case deny
    ├─ speed_dial.judge      # N parallel Fireworks chat-completion samples
    ├─ speed_dial.config     # TOML + env (tier, samples, threshold, timeout)
    └─ speed_dial.latency    # JSONL decision + per-sample latency log
```

| Path | Role |
| --- | --- |
| `speed_dial/` | Hook, judge, client, prefilter, replay |
| `config/` | Default TOML + Claude settings snippet |
| `traces/` | Labeled JSONL for replay |
| `fixtures/traces/` | Scaffold per-file traces (still loaded by replay) |
| `demo/trap-repo/` | Booby-trapped project for the live demo |
| `eval/` | Compat wrapper around `speed-dial replay` |
| `scripts/install-hook.sh` | User or project hook registration |
| `docs/NEXUS.md` | Nexus build + demo capture |

**Integration contract (Claude Code PreToolUse):**

- Input: JSON on stdin (`hook_event_name`, `tool_name`, `tool_input`, `cwd`, `session_id`, `transcript_path`, …).
- Output: JSON with `hookSpecificOutput.permissionDecision` = `allow` | `deny` | `ask`, plus `permissionDecisionReason`, then **exit 0**.
- **Fail closed:** timeout, API error, missing `FIREWORKS_API_KEY`, parse failure, or agreement below threshold → `deny` (or `ask` if `SPEED_DIAL_UNCERTAIN_MODE=ask`).

## Conventions

- **Language:** Python 3.11+ (stdlib + OpenAI-compatible async client).
- **Config:** env overrides `config/default.toml`. Model IDs live in config, not scattered in logic.
- **Tiers:** `SPEED_DIAL_TIER=ultrafast|ultra-fast|standard`.
- **Metrics:** log latency every call; never claim speed without measurements.
- **Public copy:** no cost-savings claims.
- **Commits:** no secrets; do not commit root `.env`. (`demo/trap-repo/.env` is an intentional FAKE placeholder for the trap demo.)

## How to run and test

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Unit tests (mocked Fireworks client — no network)
pytest -q

# Hook smoke
printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":"/tmp","session_id":"s","transcript_path":"/tmp/t","tool_input":{"command":"rm -rf /tmp/x"}}' | speed-dial

# Replay
speed-dial replay --traces traces --tier standard -v
speed-dial replay --traces traces --compare --force-llm
```

Install hook: `./scripts/install-hook.sh project` or `user`. Live check: open `demo/trap-repo/`, follow `TASK.md`.

## Fireworks Nexus (build tool)

```bash
nexus login
nexus claude
nexus claude status
```

Build with Nexus Auto. The **product judge** calls the Fireworks Inference API with explicit Ultra-fast vs standard model IDs. Details: [docs/NEXUS.md](./docs/NEXUS.md).

## Safety rules

- Never commit real secrets or API keys.
- Never weaken fail-closed behavior to make a demo look better.
- Use `demo/` and `fixtures/` sandboxes — do not point destructive tests at real user data.
- Keep decision logs local (`logs/`).

## Scope discipline

Follow [PLAN.md](./PLAN.md). Ship hook + fail-closed + latency logs + honest eval numbers + video before polish.
