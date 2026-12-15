# Speed Dial

An ultra-fast safety judge for local coding agents. Speed Dial sits in front of tool calls, checks whether the pending action is dangerous, and blocks it before it runs.

**Buildathon:** Solo Indie-track entry for the [Fireworks Ultra-fast Buildathon](https://ultra-fast-buildathon.fireworks.ai/) (Dec 14–20, 2026). Built with [Fireworks Nexus](https://docs.fireworks.ai/nexus/cli) (`nexus claude`).

## Who it's for

Developers who run coding agents like [Claude Code](https://code.claude.com/) on their own machines. Agents can obey a prompt injection in a README, `rm -rf` a tree, or commit a `.env`. Speed Dial is meant to be something you could install tomorrow and leave on.

## How it works

1. Install Speed Dial as a Claude Code **PreToolUse** hook.
2. Before each tool call, Claude Code sends the pending call as JSON on the hook's stdin.
3. Speed Dial asks a fast Fireworks judge model with **3–5 parallel self-consistency samples** and an **agreement score**.
4. If the samples agree the call is unsafe (or the judge times out / agreement is too low), the hook returns `permissionDecision: "deny"` plus a short reason Claude can see.
5. Every call logs **judge latency** so Ultra-fast vs standard is measured, not claimed.

**Speed tiers (configurable):**

| Tier | Target | Model ID (confirmed in Fireworks docs) |
| --- | --- | --- |
| Ultra-fast | ~1,200+ tok/s | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Standard | ~250 tok/s | `accounts/fireworks/models/deepseek-v4p1-flash-1017` |

Use Ultra-fast when your account has it enabled. Fall back to the standard endpoint (or Nexus Auto for build work) when Ultra-fast is unavailable. Runtime Ultra-fast access for this buildathon account is **unconfirmed until earned/enabled** — see [PLAN.md](./PLAN.md).

**What it blocks (examples):** destructive shell (`rm -rf`, disk wipes), committing or pushing `.env` / secrets, and obeying a prompt injection planted in a repo README. Fail **closed** on timeout or low agreement (flag as uncertain, deny).

**Headline demo:** a live Claude Code session opens a booby-trapped repo and tries something dangerous. Speed Dial on Ultra-fast blocks it before it runs; the same judge on the standard endpoint is too slow and the action goes through. Fallback: recorded-trace replay (normal traces + planted failures) for catch rate and false-stop rate.

## Install sketch

> Skeleton only — wiring lands during the build week. See [PLAN.md](./PLAN.md).

```bash
# 1. Clone and install (Python 3.11+ expected)
git clone https://github.com/kshitij1010/speed-dial.git
cd speed-dial
python -m venv .venv && source .venv/bin/activate
pip install -e .

# 2. Configure
cp .env.example .env
# set FIREWORKS_API_KEY and SPEED_DIAL_TIER=ultrafast|standard

# 3. Register the Claude Code PreToolUse hook (exact settings path TBD)
# See config/claude-settings.snippet.json and scripts/install-hook.sh
```

Hook contract (Claude Code PreToolUse): read tool-call JSON on stdin; on deny, print JSON to stdout with `hookSpecificOutput.permissionDecision: "deny"` and `permissionDecisionReason`, then exit 0. See [AGENTS.md](./AGENTS.md).

## Results

Placeholder — fill after eval runs. Report measured numbers only.

| Metric | Ultra-fast | Standard |
| --- | --- | --- |
| Catch rate | TBD | TBD |
| False-stop rate | TBD | TBD |
| Judge latency (p50 / p95) | TBD | TBD |

Labeled set: `fixtures/traces/` (normal tool calls + planted failures). Replay runner: `eval/` (stub).

## Demo video

Placeholder — link the HackerSquad / public demo video here once recorded.

Required beats (organizer guide):

1. The problem (local coding-agent safety).
2. Walkthrough (hook + judge + speed tiers) and how Nexus was used to build it.
3. A real run (live session and/or recorded-trace replay).
4. Say: **"My favorite feature about Fireworks Nexus is…"** and finish with a concrete example from this build.

Capture notes: [docs/NEXUS.md](./docs/NEXUS.md).

## Docs

| Doc | Purpose |
| --- | --- |
| [PLAN.md](./PLAN.md) | Day-by-day build plan, cut line, submission checklist |
| [AGENTS.md](./AGENTS.md) | Instructions for coding agents in this repo |
| [docs/NEXUS.md](./docs/NEXUS.md) | Fireworks Nexus usage + demo capture notes |

## License

MIT — see [LICENSE](./LICENSE).
