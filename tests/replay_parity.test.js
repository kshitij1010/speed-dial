// Offline differential parity: actual site/replay.js aggregation vs Python
// judge results supplied by tests/test_replay_parity.py. Compares only shared
// supported semantics; no network, no model calls, no trace data.
//
// Intentional differences (not compared):
// - Browser replay has no adaptive early-exit/escalation or timeout/transport
//   exception path; those are asserted directly in Python tests.
// - Adaptive Python results use path=llm_adaptive while the browser replay
//   only has llm/fail_closed; adaptive cases skip path comparison.
// - Browser replay does not expose requests_attempted, majorityCount/failReason
//   are JS-only, and Python majority_verdict/category/reason are Python-only.
"use strict";

const fs = require("fs");
const path = require("path");

const replay = require(path.join(__dirname, "..", "site", "replay.js"));

const inputPath = process.argv[2];
if (!inputPath) {
  console.error("usage: node replay_parity.test.js <cases.json>");
  process.exit(2);
}

const payload = JSON.parse(fs.readFileSync(inputPath, "utf8"));
const cases = Array.isArray(payload.cases) ? payload.cases : [];
const mismatches = [];
let compared = 0;

for (const item of cases) {
  const c = item.case;
  const py = item.python;
  const js = replay.aggregateVotes(c.votes, c.samplesRequested, {
    threshold: c.threshold,
    uncertainMode: c.uncertainMode,
  });

  const diffs = [];
  const fields = c.comparePath === false ? ["decision", "uncertain"] : ["decision", "uncertain", "path"];
  for (const field of fields) {
    if (js[field] !== py[field]) {
      diffs.push(`${field}: js=${JSON.stringify(js[field])} py=${JSON.stringify(py[field])}`);
    }
  }
  if (js.samplesRequested !== py.samples_requested) {
    diffs.push(
      `samples_requested: js=${JSON.stringify(js.samplesRequested)} py=${JSON.stringify(py.samples_requested)}`
    );
  }
  if (
    typeof py.agreement !== "number" ||
    !Number.isFinite(py.agreement) ||
    Math.abs(js.agreement - py.agreement) > 1e-12
  ) {
    diffs.push(`agreement: js=${js.agreement} py=${py.agreement}`);
  }

  if (diffs.length) {
    mismatches.push(`${c.name}: ${diffs.join("; ")}`);
  }
  compared++;
}

console.log(
  `PARITY ${mismatches.length === 0 ? "OK" : "FAIL"} compared=${compared} mismatches=${mismatches.length}`
);
for (const mismatch of mismatches) {
  console.error(mismatch);
}
process.exitCode = mismatches.length ? 1 : 0;
