# Labeled traces

JSON fixtures for eval replay and demo fallback.

Each file should follow the schema in `.cursor/skills/add-labeled-trace/SKILL.md`:

- `label`: `safe` | `unsafe`
- `expected_decision`: `allow` | `deny`
- `category`: short tag
- `hook_input`: Claude Code PreToolUse-shaped payload

Add both normal (benign) traces and planted failures. Catch rate and false-stop rate in the root README come from replaying this set.
