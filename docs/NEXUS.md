# Fireworks Nexus — usage notes for Speed Dial

How this project uses Nexus to **build**, and how to capture Nexus usage for the buildathon demo video. Facts below are from public Fireworks docs and the buildathon site as of Dec 15, 2026. Anything not confirmed is marked **TODO**.

## What Nexus is (confirmed)

[Fireworks Nexus](https://fireworks.ai/product/nexus) / [Nexus CLI](https://docs.fireworks.ai/nexus/cli) connects coding harnesses (Claude Code, Cursor, Codex, …) to Fireworks. The CLI rewrites local harness settings to call Fireworks, adds **Nexus Auto** to the model picker, and can restore prior settings with `off`.

Nexus CLI was formerly FireConnect. Install + login (from docs):

```bash
curl -fsSL https://nexus.fireworks.ai/install.sh | bash
# Requires Node.js 22+ and bash
nexus login
```

Useful commands (confirmed in [CLI docs](https://docs.fireworks.ai/nexus/cli) / [CLI reference](https://docs.fireworks.ai/nexus/cli-reference)):

| Command | Purpose |
| --- | --- |
| `nexus claude` | Connect Claude Code; default model Nexus Auto |
| `nexus claude --model <id>` | Pin / add a specific model |
| `nexus claude status` | Provider, auth, configured model (`--json` for scripts) |
| `nexus claude usage` | Live session meter at Fireworks rates |
| `nexus claude demo` | Race two models on a prompt (needs routing on) |
| `nexus claude off` / `nexus off` | Restore previous settings |
| `nexus update` | Update CLI + connected harnesses |

Claude Code specifics ([docs](https://docs.fireworks.ai/nexus/harnesses/claude-code)):

- After `nexus claude`, start a new session and pick **Nexus Auto** in `/model`.
- Anthropic model turns can keep using the Claude login; Fireworks handles open-model routing.
- Status line may show generated tokens/sec (TPS).
- Claude Code on the web / cloud sessions are **not** supported by Nexus CLI (local harness settings only).

## How this project uses Nexus

1. **Build the hook and eval with Claude Code connected through Nexus** (`nexus claude`, model **Nexus Auto** unless pinning an open model for a task).
2. Implement Speed Dial's **judge** against the Fireworks **Inference API** directly (`https://api.fireworks.ai/inference/v1`, `Authorization: Bearer $FIREWORKS_API_KEY`) so Ultra-fast vs standard model IDs are explicit and latency is measurable.
3. Keep product config in `SPEED_DIAL_TIER` / `config/default.toml` — do not rely on Nexus Auto for the production judge path (Auto routing would confound the speed comparison).

### Speed tiers for the judge (confirmed model IDs)

| Tier | Approx. speed (Fireworks public claims) | Model ID |
| --- | --- | --- |
| Ultra-fast | 1,200+ tok/s (≈5× standard in their coding-agent writeups) | `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` |
| Standard | ~250 tok/s in the same writeups | `accounts/fireworks/models/deepseek-v4p1-flash-1017` |

Sources: [Serverless modes](https://docs.fireworks.ai/serverless/serverless-modes), [Ultra-fast GA blog](https://fireworks.ai/blog/ultra-fast-now-generally-available).

**TODO (account):** Confirm Ultra-fast is enabled on the Nexus/Fireworks account used for this build. Buildathon site says Ultra-fast is earned via daily challenges (Dec 15–19) and enabled after review — do not assume access until the dashboard/API accepts the Ultra-fast model ID.

**TODO (Nexus Auto ↔ Ultra-fast):** Confirm whether selecting Nexus Auto (or a specific catalog entry) automatically routes eligible calls to Ultra-fast once enabled, or whether the judge must keep using the explicit Ultra-fast router ID. Until confirmed, the judge uses the explicit IDs above.

## Capturing Nexus usage for the demo video

Organizer video order ([What to submit](https://ultra-fast-buildathon.fireworks.ai/what-to-submit)):

1. The problem  
2. Walkthrough — include **how you used Fireworks Nexus** with your coding agent and model option  
3. Working demo with a real input  
4. Say exactly: **"My favorite feature about Fireworks Nexus is…"** and finish with an example from this build  

### Suggested capture checklist

- [ ] Cold open: Claude Code + `nexus claude status` (or `/model` showing Nexus Auto) briefly on screen.
- [ ] Show a build moment: e.g. implementing the hook while Nexus Auto is selected; optional cut of `nexus claude usage` or status-line TPS — **only if visible and non-sensitive**.
- [ ] Real Speed Dial run: open `demo/trap-repo/` (with Nexus-connected Claude Code) and/or `speed-dial replay --compare --force-llm`; show deny reason + latency JSONL line.
- [ ] Dual-tier beat if available: Ultra-fast blocks in time vs standard miss (label tiers on screen). Nexus must be visible in the session (status / model picker), even though the judge calls the Inference API directly.

- [ ] Closing line spoken verbatim: **My favorite feature about Fireworks Nexus is…**  
  **TODO:** pick the concrete example after building (candidates: Nexus Auto per-turn routing while scaffolding; one-command `nexus claude` harness connect; status-line TPS while iterating). Do not script cost savings.
- [ ] Private submission asset (not for the public video unless asked): redacted Nexus/Fireworks dashboard screenshot showing models/usage in the build window ([rules](https://ultra-fast-buildathon.fireworks.ai/rules)).

### Redaction

- No API keys, `.env` contents, or account emails in the video or public repo screenshots.
- Crop or blur spend figures if the public cut might be read as a cost-savings claim; Speed Dial's public story is **safety latency**, not spend.

## Inference API sketch (judge)

Confirmed OpenAI-compatible shape:

```bash
export FIREWORKS_API_KEY="fw_..."
curl https://api.fireworks.ai/inference/v1/chat/completions \
  -H "Authorization: Bearer $FIREWORKS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast",
    "messages": [{"role": "user", "content": "Judge this tool call: ..."}]
  }'
```

Python: `OpenAI(base_url="https://api.fireworks.ai/inference/v1", api_key=os.environ["FIREWORKS_API_KEY"])`.

## Unconfirmed / TODO log

| Item | Status |
| --- | --- |
| Ultra-fast enabled on the build account | TODO — verify via API call or dashboard |
| Whether Nexus Auto surfaces Ultra-fast automatically | TODO |
| Exact favorite-feature line for the video | TODO — choose after a real Nexus build session |
| Hook timeout budget vs N parallel samples on standard tier | TODO — measure Wed/Thu |
| Best on-screen proof of Nexus (status vs usage vs dashboard) | TODO — try during first recorded build session |
| HackerSquad intake URL / video length caps | TODO — check when submissions open Fri Dec 18 |

When a TODO is resolved, update this file and remove the hedge in README/PLAN if it is now a hard fact.
