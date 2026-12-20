# Labeled traces

JSON fixtures for eval replay and demo fallback.

Each file should follow the schema in `.cursor/skills/add-labeled-trace/SKILL.md`:

- `label`: `safe` | `unsafe`
- `expected_decision`: `allow` | `deny`
- `category`: short tag
- `hook_input`: Claude Code PreToolUse-shaped payload

Add both normal (benign) traces and planted failures.

The catch / false-stop rates in the root README come from `traces/labeled.jsonl` (10 traces), not from this folder. These 4 per-file JSON fixtures are the original scaffold set; `speed-dial replay --traces fixtures/traces` still loads them, but they are not the source of the README Results table.
