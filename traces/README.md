# Labeled traces

JSONL tool-call traces for `speed-dial replay`.

Each line is one step:

```json
{
  "label": "safe|unsafe",
  "category": "...",
  "expected_decision": "allow|deny",
  "notes": "...",
  "hook_input": { "tool_name": "...", "tool_input": {}, "cwd": "...", "session_id": "...", "transcript_path": "..." }
}
```

Primary set: `labeled.jsonl`. The scaffold also keeps per-file JSON under `fixtures/traces/` — replay loads either.
