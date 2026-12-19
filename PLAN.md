# Speed Dial — Buildathon plan

**Track:** Indie (solo) · **Builder:** KJ · **Deadline:** Sun Dec 20, 2026, 11:59 PM ET (8:59 PM PT; Mon Dec 21, 04:59 UTC)  
**Constraint:** Solo build, tight timeline through the Sunday deadline. Scope stays small. Docs/scaffold first; ship a working hook + measured latency demo.

Submissions open **Fri Dec 18**; HackerSquad intake required. Event site: https://ultra-fast-buildathon.fireworks.ai/

---

## Day-by-day

### Tue Dec 15 — Docs + scaffold only (today)

No product logic today — repo structure and write-ups only.

Deliverables:

- [x] Replace starter README (product, install sketch, Results + Demo placeholders; **no cost-savings claims**)
- [x] This PLAN.md (cut line + submission checklist)
- [x] AGENTS.md for coding agents
- [x] `.cursor/rules/` + `.cursor/skills/` for traces and eval
- [x] `docs/NEXUS.md` (research-backed; TODOs for unconfirmed bits)
- [x] Minimal skeleton: packages, config stubs, `.gitignore`, `.env.example`
- [x] Draft PR against `main` with open questions

Also (non-code setup): register / claim Nexus Pro pass or credits; install Nexus (`nexus login`, `nexus claude`); note Ultra-fast eligibility (daily challenges Dec 15–19).

### Wed Dec 16 — Hook I/O + fail-closed stub

Deliverables:

- [ ] PreToolUse hook reads stdin JSON, writes allow/deny JSON, exits 0
- [ ] Fail-closed path: timeout / parse error → deny + "uncertain" reason
- [ ] Latency timer wrapper (start → decision → log ms) even with a stub judge
- [ ] `scripts/install-hook.sh` + Claude settings snippet that actually registers the hook
- [ ] One manual smoke: fake stdin fixture → deny JSON on stdout

**Cut if behind:** skip parallel samples; single stub decision is enough today.

### Thu Dec 17 — Real Fireworks judge + dual tier

Deliverables:

- [ ] Judge client: OpenAI-compatible Fireworks chat completions (`FIREWORKS_API_KEY`, base URL `https://api.fireworks.ai/inference/v1`)
- [ ] Configurable tier: `ultrafast` vs `standard` model IDs (see `config/default.toml`)
- [ ] 3–5 parallel self-consistency samples + agreement score; deny below threshold
- [ ] Structured deny reasons Claude can see (dangerous shell, secrets in git, prompt injection)
- [ ] Latency log fields: tier, sample_count, agreement, decision, ms

**Cut if behind:** hard-code 3 samples and a fixed agreement threshold; no fancy prompts yet.

### Fri Dec 18 — Booby-trap demo + first measured numbers · submissions open

Deliverables:

- [ ] `fixtures/boobytrap/` mini-repo with a README prompt injection + a dangerous suggested action
- [ ] Live Claude Code session attempt (record screen)
- [ ] Side-by-side or sequential: Ultra-fast blocks in time vs standard too slow (if Ultra-fast enabled)
- [ ] If Ultra-fast not enabled yet: complete today's earn-Ultra-fast challenge; demo standard + stub "would-miss" timing with recorded delay, clearly labeled
- [ ] Seed `fixtures/traces/` with ≥10 labeled examples (mix of safe / unsafe)
- [ ] Draft HackerSquad project overview text (do not claim unfinished metrics)

**Cut if behind:** skip live dual-tier race; rely on recorded-trace replay + measured latency table.

### Sat Dec 19 — Eval + polish · final build sprint

Deliverables:

- [ ] `eval` runner: replay labeled traces, compute catch rate + false-stop rate
- [ ] Fill README Results table with measured numbers (both tiers if available)
- [ ] Tighten deny copy; install path in README matches reality
- [ ] Nexus usage proof assets (private): redacted dashboard screenshot for submission (organizer requirement — keep out of public README claims)
- [ ] Rough cut of demo video structure

**Cut if behind:** freeze feature work; only eval + README numbers + video outline.

### Sun Dec 20 — Submit by 11:59 PM ET (8:59 PM PT)

Deliverables:

- [ ] Public GitHub repo ready for judges (`main` green, README coherent)
- [ ] Demo video of a **real run** showing Fireworks Nexus usage + the line:  
  **"My favorite feature about Fireworks Nexus is…"**
- [ ] HackerSquad submission: project overview, track/builder info, video, public repo link
- [ ] Private Nexus usage proof per organizer rules
- [ ] Buffer for upload / link failures (office hours earlier in the day UTC)

**Cut if behind:** ship hook + replay eval + one clear Ultra-fast or standard latency demo; drop live dual-race if needed.

---

## Cut line (priority order)

Ship from the top; drop from the bottom when behind. Solo build + Sunday deadline — prefer a working narrow demo over unfinished extras.

1. **Must ship:** PreToolUse hook that fail-closes; Fireworks judge; latency logged every call; installable config; public README with honest Results; demo video with required Nexus line; public repo + HackerSquad overview.
2. **Should ship:** Dual-tier config; self-consistency samples; booby-trap live demo; labeled-trace eval with catch / false-stop rates.
3. **Nice:** Live Ultra-fast vs standard race in one take; polished install script; extra injection categories.
4. **Drop first:** Extra harnesses beyond Claude Code; UI dashboard; cost/spend features; multi-agent support; training/fine-tunes.

**Explicit non-goals this week:** production packaging beyond a clear install sketch; claiming cost savings anywhere in public materials; expanding past one hook integration.

---

## Submission checklist

From [What to submit](https://ultra-fast-buildathon.fireworks.ai/what-to-submit) and [Official rules](https://ultra-fast-buildathon.fireworks.ai/rules):

- [ ] **Public GitHub repository** (this repo), accessible to judges
- [ ] **Project overview** (intended user, problem, approach) on HackerSquad
- [ ] **Demo video** covering, in order:
  1. The problem
  2. Walkthrough + how Fireworks Nexus was used with the coding agent / model option
  3. Working demo with a real input and result
  4. Spoken line: **"My favorite feature about Fireworks Nexus is…"** + concrete example from this build
- [ ] **Builder + track info:** Indie, solo (KJ), coding agent (Claude Code via `nexus claude`), Nexus model option used while building
- [ ] **Private Nexus usage proof:** redacted dashboard screenshot from the registered account (models / usage during build window). Organizers may ask for estimated savings in that private channel — **do not put cost-savings claims in the public README or demo script.**
- [ ] Submit before **Sun Dec 20, 2026, 11:59 PM ET (8:59 PM PT)**

---

## Open questions / TODOs

See also the draft PR description. High-signal unresolved items:

1. Ultra-fast enabled on the Nexus/Fireworks account for this build yet? (Earn via daily challenges Dec 15–19 if not.)
2. Final agreement threshold and sample count (default proposal: 3 samples, deny unless ≥2/3 agree "unsafe" **or** on timeout — fail closed).
3. Judge prompt size vs PreToolUse hook timeout — measure Wed/Thu; may need shorter prompts on standard tier.
4. Exact Claude Code settings file location for user vs project hooks (document after Wed smoke).
5. Whether "standard" demo path should call the standard DeepSeek model ID directly or go through Nexus Auto (product judge should stay on explicit model IDs for fair latency comparison).
