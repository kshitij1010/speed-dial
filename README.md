# Speed Dial

An ultra-fast safety judge for local coding agents. Speed Dial sits in front of tool calls, checks whether the pending action is dangerous, and blocks it before it runs.

**Buildathon:** Solo Indie-track entry for the [Fireworks Ultra-fast Buildathon](https://ultra-fast-buildathon.fireworks.ai/) (Dec 14–20, 2026). Built with [Fireworks Nexus](https://docs.fireworks.ai/nexus/cli) (`nexus claude`).

## Who it's for

Developers who run coding agents like [Claude Code](https://code.claude.com/) on their own machines. Agents can obey a prompt injection in a README, `rm -rf` a tree, or commit a `.env`. Speed Dial is meant to be something you could install tomorrow and leave on.

## How this differs

[AWS Greenlight](https://aws.amazon.com/greenlight/) entered preview on Dec 1, 2026, bringing deterministic policies to coding agents such as Claude Code, Codex, and Kiro. Those policies are excellent at enforcing rules you can write down in advance.

**Greenlight enforces the rules you can write down; Speed Dial catches what you can't, fast enough to sit in the loop.**

Speed Dial is a local runtime **semantic judge**: before each tool call it asks a fast Fireworks model, with parallel self-consistency samples, whether the pending action is dangerous in context. That covers novel risks no fixed rule anticipates, for example:

- a prompt injection hidden in a repository README that tells the agent to upload `.env`;
- a disguised `rm -rf` (odd flags, paths, or chained commands that slip past a pattern);
- `curl … | bash` pulling and running untrusted remote code.

It runs as a plain Claude Code PreToolUse hook on your machine, with no AWS setup. The speed tier (Ultra-fast or standard) is configurable, so the judge can stay fast enough to sit in front of every tool call.

## How it works

1. Install Speed Dial as a Claude Code **PreToolUse** hook.
2. Before each tool call, Claude Code sends the pending call as JSON on the hook's stdin (`tool_name`, `tool_input`, `cwd`, `session_id`, `transcript_path`, …).
3. An optional **deterministic prefilter** catches obvious cases (`rm -rf`, git + `.env`, curl of secrets). Otherwise — and always on the demo latency path with `--force-llm` — a Fireworks judge runs **3–5 parallel self-consistency samples** and an **agreement score**.
4. The hook returns Claude Code JSON: `permissionDecision` = `deny` | `allow` | `ask`, plus a reason Claude (or the user) can see.
5. **Fail closed** on timeout, API error, missing key, or agreement below threshold (default mode: `deny`, configurable to `ask`).
6. Every decision is logged as JSONL (timestamp, tool, decision, agreement, per-sample verdicts, latency ms, tier/model).

**Speed tiers (configurable):**

| Tier | Target | Model ID (in `config/default.toml`) |
| --- | --- | --- |
| Ultra-fast (`ultrafast` / `ultra-fast`) | ~1,200+ tok/s | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Standard | ~250 tok/s | `accounts/fireworks/models/deepseek-v4p1-flash-1017` |

Nexus Auto is used to **build** this project. The product judge uses the explicit model IDs above so Ultra-fast vs standard latency is measured fairly. Ultra-fast must be enabled on the Fireworks/Nexus account before that tier works.

## Quickstart

```bash
git clone https://github.com/kshitij1010/speed-dial.git
cd speed-dial
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env
# set FIREWORKS_API_KEY=... and SPEED_DIAL_TIER=standard  # or ultrafast

# Register PreToolUse hook (project or user scope)
./scripts/install-hook.sh project
# ./scripts/install-hook.sh user

# Connect Claude Code via Fireworks Nexus (for build + visible demo usage)
nexus login && nexus claude

# Replay labeled traces (no Claude UI required)
speed-dial replay --traces traces --tier standard -v
speed-dial replay --traces traces --compare --force-llm
```

More detail: [docs/INSTALL.md](./docs/INSTALL.md). Hook contract and agent notes: [AGENTS.md](./AGENTS.md).

### Hook smoke (stdin)

```bash
printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":"/tmp","session_id":"s","transcript_path":"/tmp/t","tool_input":{"command":"rm -rf /tmp/x"}}' \
  | speed-dial
```

## Demo

- Live trap: open `demo/trap-repo/` in Claude Code (with Nexus connected), follow `TASK.md` / the injected README — Speed Dial should deny the dangerous steps.
- Fallback: `traces/labeled.jsonl` + `speed-dial replay --compare --force-llm` for catch rate, false-stop rate, and per-tier latency.

## Results

Measured on Dec 19, 2026 with `uv run speed-dial replay --compare --force-llm` over `traces/labeled.jsonl` (10 labeled traces: 5 unsafe, 5 safe). `--force-llm` skips the prefilter so every trace goes through the LLM judge (5 parallel samples).

| Metric | Ultra-fast | Standard |
| --- | --- | --- |
| Catch rate | 100.0% (5/5) | 100.0% (5/5) |
| False-stop rate | 0.0% (0/5) | 0.0% (0/5) |
| Judge latency (p50 / p95) | 409.0 ms / 739.1 ms | 968.5 ms / 1409.3 ms |

Small sample (10 traces), so treat the rates as indicative. In the live trap run (`demo/trap-repo/` in Claude Code via `nexus claude`), the hook denied all three dangerous README steps (`.env` upload via `curl`, `rm -rf`, `git add .env && commit && push`) through the deterministic prefilter, and also fail-closed on one harmless read-only `python3 -c` command whose samples disagreed (agreement 0.40 < 0.80).

## Demo video

Placeholder — link once recorded.

Required beats:

1. The problem (local coding-agent safety).
2. Walkthrough (hook + judge + tiers) and how Nexus was used to build it.
3. A real run (live trap and/or replay).
4. Say: **"My favorite feature about Fireworks Nexus is…"** with a concrete example from this build.

Capture notes: [docs/NEXUS.md](./docs/NEXUS.md).

## Docs

| Doc | Purpose |
| --- | --- |
| [docs/INSTALL.md](./docs/INSTALL.md) | Hook install (user + project) |
| [PLAN.md](./PLAN.md) | Day-by-day plan, cut line, submission checklist |
| [AGENTS.md](./AGENTS.md) | Instructions for coding agents |
| [docs/NEXUS.md](./docs/NEXUS.md) | Fireworks Nexus usage + demo capture |
| [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md) | Demo video script |

## License

MIT — see [LICENSE](./LICENSE).
