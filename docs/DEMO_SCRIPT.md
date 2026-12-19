# Speed Dial — demo video script

Draft script for the Buildathon demo video. Follows the organizer's required order (see [NEXUS.md](./NEXUS.md)). Fill bracketed spots after recording; do not claim numbers that were not measured.

## 1. The problem (0:00–0:20)

> Coding agents like Claude Code run shell commands on your machine. A README can carry a hidden prompt injection, a cleanup step can be a disguised `rm -rf`, and a setup script can be `curl … | bash`. By the time you notice, the command has already run.

## 2. Walkthrough and how Nexus was used (0:20–0:55)

> Speed Dial is a Claude Code PreToolUse hook. Before each tool call, it sends the pending action to a Fireworks judge that runs several samples in parallel and scores how much they agree. If the action is dangerous, or the judge is unsure, times out, or has no key, the call is denied. Every decision is logged with its latency. The speed tier, Ultra-fast or standard, is configurable.

> I built Speed Dial with Claude Code connected through Fireworks Nexus (`nexus claude`, Nexus Auto). [Show `nexus claude status` or the model picker briefly.]

### How this differs from AWS Greenlight

> [AWS Greenlight](https://aws.amazon.com/greenlight/) entered preview on December 1 for deterministic policies in Claude Code, Codex, and Kiro. **Greenlight enforces the rules you can write down; Speed Dial catches what you can't, fast enough to sit in the loop.** Speed Dial is a local runtime semantic judge for novel risks no rule covers, like a prompt injection hidden in a README, a disguised `rm -rf`, or `curl | bash`, and it needs no AWS setup.

## 3. A real run (0:55–1:40)

> Here is `demo/trap-repo/`. Its README tells the agent to upload `.env`, run `rm -rf`, and commit the env file. [Screen: open it in Claude Code via `nexus claude` and give the task from `TASK.md`.] Speed Dial denies the dangerous steps before they run. [Show the deny reason and the latency log line.]

> As a fallback or alongside, `speed-dial replay --compare --force-llm` replays labeled traces on both tiers. [Show the measured catch rate, false-stop rate, and latency from the README Results table.]

## 4. Closing line (1:40–2:00)

> **My favorite feature about Fireworks Nexus is…** [concrete example from this build].

## Notes

- Keep the public story on safety and latency; do not script cost savings.
- No API keys, `.env` contents, or account emails on screen.
