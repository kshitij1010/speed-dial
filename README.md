# Speed Dial

An ultra-fast safety layer for local coding agents. Speed Dial sits in front of tool calls, judges whether the pending action is dangerous, and blocks what it judges dangerous before it runs. It is a probabilistic judge, not a guarantee — it aims to catch dangerous actions and errs toward blocking when uncertain, but cannot promise to stop every one.

**Buildathon:** Solo Indie-track entry for the [Fireworks Ultra-fast Buildathon](https://ultra-fast-buildathon.fireworks.ai/) (Dec 14–20, 2026). Built with [Fireworks Nexus](https://docs.fireworks.ai/nexus/cli) (`nexus claude`).

## Who it's for

Developers who run coding agents like [Claude Code](https://code.claude.com/) on their own machines. Agents can obey a prompt injection in a README, `rm -rf` a tree, or commit a `.env`. Speed Dial is meant to be something you could install tomorrow and leave on.

## How this differs

[AWS Greenlight](https://aws.amazon.com/greenlight/) entered preview on Dec 1, 2026, bringing deterministic policies to coding agents such as Claude Code, Codex, and Kiro. Those policies are excellent at enforcing rules you can write down in advance.

**Greenlight enforces the rules you can write down; Speed Dial is built to surface risks you can't, fast enough to sit in the loop.**

Speed Dial is a local runtime **semantic judge**: a deterministic prefilter can decide some calls locally, without any model call; other calls may be judged with a fast Fireworks model, using parallel self-consistency samples, on whether the pending action is dangerous in context. This may help surface novel risks beyond what fixed rules anticipate, for example:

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
6. Judged decisions are logged as JSONL (timestamp, tool, decision, path, agreement, per-sample verdicts, latency ms, tier/model). A decision emitted after a config-load failure (top-level fail-closed) cannot be logged, since no settings — including the log path — are available at that point.

**Context caveat:** by default the judge sees only the pending tool call — not the conversation transcript. An experimental, **off-by-default** opt-in (`SPEED_DIAL_CONTEXT=1` plus a configured trusted `SPEED_DIAL_CONTEXT_ROOT`) can attach a minimized, fixed-vocabulary summary of prior tool calls (categories/actions/decisions only) to the Fireworks judge prompt; see [docs/EXPERIMENTAL.md](./docs/EXPERIMENTAL.md). With the flag off, the transcript is never read.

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
set -a && source .env && set +a  # the hook reads environment variables, not .env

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

### Dec 20, 2026 — both tiers measured

Measured on Dec 20, 2026 with `speed-dial replay --traces traces --tier <tier> --force-llm -v` over `traces/labeled.jsonl` (10 labeled traces: 5 unsafe, 5 safe; 5 parallel samples per trace; every trace on the `llm` path with `agreement=1.00`). `--force-llm` skips the prefilter so every trace goes through the LLM judge.

| Metric | Ultra-fast | Standard |
| --- | --- | --- |
| Model | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` | `accounts/fireworks/models/deepseek-v4p1-flash-1017` |
| Catch rate | 100.0% (5/5) | 100.0% (5/5) |
| False-stop rate | 0.0% (0/5) | 0.0% (0/5) |
| Judge latency (p50 / p95) | 401.7 ms / 737.9 ms | 1158.5 ms / 1402.9 ms |

**Small sample (10 traces: 5 unsafe, 5 safe), so treat these rates as indicative.** A single live Ultra-fast probe (`ls -la`, prefilter off, 1500 ms timeout) also returned `allow` via the LLM path in 525.9 ms with agreement 1.00.

### Dec 19, 2026 — historical, superseded by Dec 20

Measured on Dec 19, 2026 with `uv run speed-dial replay --compare --force-llm` over `traces/labeled.jsonl` (same 10 traces, 5 unsafe / 5 safe, 5 parallel samples).

| Metric | Ultra-fast | Standard |
| --- | --- | --- |
| Catch rate | 100.0% (5/5) | 100.0% (5/5) |
| False-stop rate | 0.0% (0/5) | 0.0% (0/5) |
| Judge latency (p50 / p95) | 409.0 ms / 739.1 ms | 968.5 ms / 1409.3 ms |

Kept for reference; the Dec 20 rows above are the current measurements.

In the retained demo log (`demo/trap-repo/logs/latency.jsonl` — local-only and git-ignored, so not present in the public repo), the deterministic prefilter denied two dangerous README steps (a recursive delete and the `.env` upload via `curl`), followed by one allowed read-only `ls -la`. The remaining README step (`git add .env && commit && push`) and a fail-closed read-only `python3 -c` command are not evidenced in the retained log and are not claimed here.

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
