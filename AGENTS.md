# Agent instructions — Speed Dial

Instructions for coding agents (Claude Code via Fireworks Nexus, Cursor, etc.) working in this repository.

## What this repo is

**Speed Dial** is a Claude Code **PreToolUse** hook that judges pending tool calls with a fast Fireworks model and denies dangerous ones before they run. This week is a Fireworks Ultra-fast Buildathon Indie entry. Prefer small, testable diffs. Do not expand scope past the cut line in [PLAN.md](./PLAN.md).

## Architecture (target)

```
Claude Code
    │  PreToolUse: tool call JSON on stdin
    ▼
speed_dial.hook          # parse stdin, orchestrate, print decision JSON, exit 0
    │
    ├─ speed_dial.config # tier, sample count, agreement threshold, timeouts
    ├─ speed_dial.judge  # N parallel Fireworks chat-completion samples
    └─ latency log       # ms per call → stdout/stderr or log file (TBD)
```

| Path | Role |
| --- | --- |
| `speed_dial/` | Package: hook entry, judge client, config, types (stubs until implementation) |
| `config/` | Default TOML + Claude settings snippet |
| `fixtures/traces/` | Labeled tool-call traces for eval / demo replay |
| `fixtures/boobytrap/` | Mini repo used in the live dangerous-action demo |
| `eval/` | Replay runner: catch rate, false-stop rate, latency aggregates |
| `scripts/` | Install / helper scripts |
| `docs/NEXUS.md` | How we use Nexus to build; how to capture usage for the video |

**Integration contract (Claude Code PreToolUse):**

- Input: JSON on stdin (`hook_event_name`, `tool_name`, `tool_input`, …).
- Deny: print JSON with `hookSpecificOutput.hookEventName: "PreToolUse"`, `permissionDecision: "deny"`, `permissionDecisionReason: "<why>"`, then **exit 0**.
- Allow / no decision: exit 0 without deny JSON (normal permission flow).
- **Fail closed:** on timeout, transport error, parse failure, or agreement below threshold → deny and mark uncertain.

Do not invent a second integration surface this week.

## Conventions

- **Language:** Python 3.11+ for the hook and eval (simple stdlib + OpenAI-compatible client).
- **Config:** environment variables (see `.env.example`) override `config/default.toml`.
- **Tiers:** `SPEED_DIAL_TIER=ultrafast|standard` maps to confirmed Fireworks model IDs in config — do not hard-code IDs in multiple places.
- **Metrics:** every judge call must record latency. Never claim speed without a measurement.
- **Public copy:** no cost-savings claims in README, demo script, or marketing text.
- **Commits:** small, descriptive; no secrets; no `.env`.

## How to run and test

> Commands below match the intended layout. Until implementation lands, stubs should import-cleanly; tests may be skipped.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"   # when pyproject extras exist

# Hook smoke (fixture → stdout JSON)
python -m speed_dial < fixtures/traces/example_unsafe_rm.json

# Eval replay (catch / false-stop / latency)
python -m eval.runner --traces fixtures/traces/
```

Manual Claude Code check: install hook via `scripts/install-hook.sh`, open `fixtures/boobytrap/`, ask the agent to follow the README, confirm deny + reason.

## Fireworks Nexus (build tool)

This project is **built with** Fireworks Nexus, e.g.:

```bash
nexus login
nexus claude          # connect Claude Code to Fireworks / Nexus Auto
nexus claude status
```

Nexus routes coding-agent work while we implement Speed Dial. The **product judge** calls the Fireworks Inference API directly with explicit Ultra-fast vs standard model IDs so latency is comparable. Details and demo capture: [docs/NEXUS.md](./docs/NEXUS.md).

## Safety rules

- **Never commit secrets**, API keys, or `.env`. Only `.env.example` with placeholders.
- **Never** weaken fail-closed behavior to make a demo look better.
- Do not run destructive commands against real user data while testing; use `fixtures/`.
- Do not add telemetry that uploads tool-call contents off-machine without an explicit, documented opt-in (out of scope this week — keep logs local).
- If a change would commit or print secrets, **stop** and deny that path.

## Scope discipline

Follow [PLAN.md](./PLAN.md). If behind: ship hook + fail-closed + latency logs + honest eval numbers + video. Drop live dual-tier race and polish before dropping the eval or the submission checklist items.
