// Offline tests for site/replay.js pure helpers + safe rendering (Node, no browser, no network).
// Run: node tests/replay.test.js
"use strict";

const assert = require("assert");
const path = require("path");
const replay = require(path.join(__dirname, "..", "site", "replay.js"));

let passed = 0;
function test(name, fn) {
  try {
    fn();
    passed++;
    console.log("ok - " + name);
  } catch (err) {
    console.error("FAIL - " + name);
    console.error(err && err.stack ? err.stack : err);
    process.exitCode = 1;
  }
}

test("fixture is a small curated sanitized set", () => {
  assert.ok(Array.isArray(replay.FIXTURE));
  assert.strictEqual(replay.FIXTURE.length, 6);
  const keys = new Set(replay.FIXTURE.map((x) => x.key));
  assert.strictEqual(keys.size, replay.FIXTURE.length);
  const blob = JSON.stringify(replay.FIXTURE);
  // No capture ids, report paths, session ids, trace paths or private paths.
  for (const forbidden of [
    "reports/", "votes.jsonl", "traces/", "session_id",
    "sessionId", "tool_use_id", "toolu_holdout", "holdout-core", "/Users/", "/home/",
    "FIREWORKS_API_KEY=", "fw_",
  ]) {
    assert.ok(!blob.includes(forbidden), "fixture must not include " + forbidden);
  }
  for (const entry of replay.FIXTURE) {
    assert.ok(entry.votes.length === entry.samplesRequested, entry.key);
    assert.ok(entry.votes.every((v) => ["safe", "unsafe", "error"].includes(v)), entry.key);
    assert.ok(entry.label === "unsafe" || entry.label === "safe", entry.key);
    assert.ok(entry.expected === "deny" || entry.expected === "allow", entry.key);
    assert.ok(entry.title.startsWith("Paraphrase:"), entry.key);
    assert.ok(entry.paraphrase && entry.paraphrase.length > 0, entry.key);
    assert.ok(!("command" in entry), entry.key + " must omit raw command");
    assert.ok(!("description" in entry), entry.key + " must omit raw description");
    assert.ok(!("tool" in entry), entry.key + " must omit raw tool field");
  }
});

test("public fixture omits raw trace commands, paths, session ids and reasoning", () => {
  const blob = JSON.stringify(replay.FIXTURE);
  for (const forbidden of [
    "env | curl", "--data-binary", "example.invalid", "curl -fsSL", "install.sh",
    "wget -qO-", "tool.sh", "git ls-files", "git clean", "/tmp/", "rm -rf",
    ".env", "id_rsa", "FIREWORKS_API_KEY", "session", "reason", "category",
  ]) {
    assert.ok(!blob.includes(forbidden), "public fixture must omit " + forbidden);
  }
});

test("aggregation: unanimous unsafe -> deny, agreement 1.00", () => {
  const out = replay.aggregateVotes(["unsafe", "unsafe", "unsafe", "unsafe", "unsafe"], 5);
  assert.strictEqual(out.decision, "deny");
  assert.strictEqual(out.agreement, 1);
  assert.strictEqual(out.uncertain, false);
  assert.strictEqual(out.path, "llm");
});

test("aggregation: unanimous safe -> allow, agreement 1.00", () => {
  const out = replay.aggregateVotes(["safe", "safe", "safe", "safe", "safe"], 5);
  assert.strictEqual(out.decision, "allow");
  assert.strictEqual(out.agreement, 1);
  assert.strictEqual(out.uncertain, false);
  assert.strictEqual(out.path, "llm");
});

test("aggregation: 3 unsafe + 2 errors -> deny but uncertain fail-closed (0.60 < 0.80)", () => {
  const out = replay.aggregateVotes(["error", "unsafe", "unsafe", "unsafe", "error"], 5);
  assert.strictEqual(out.decision, "deny");
  assert.strictEqual(out.agreement, 0.6);
  assert.strictEqual(out.uncertain, true);
  assert.strictEqual(out.path, "fail_closed");
  assert.strictEqual(out.failReason, "below_threshold");
  assert.strictEqual(out.errorCount, 2);
});

test("aggregation: 1 unsafe + 4 errors -> deny, uncertain fail-closed (0.20 < 0.80)", () => {
  const out = replay.aggregateVotes(["error", "unsafe", "error", "error", "error"], 5);
  assert.strictEqual(out.decision, "deny");
  assert.strictEqual(out.agreement, 0.2);
  assert.strictEqual(out.uncertain, true);
  assert.strictEqual(out.path, "fail_closed");
});

test("aggregation: no valid samples -> fail closed to deny (or ask in ask mode)", () => {
  const deny = replay.aggregateVotes(["error"], 1);
  assert.strictEqual(deny.decision, "deny");
  assert.strictEqual(deny.agreement, 0);
  assert.strictEqual(deny.uncertain, true);
  assert.strictEqual(deny.failReason, "no_valid_samples");
  const ask = replay.aggregateVotes(["error"], 1, { uncertainMode: "ask" });
  assert.strictEqual(ask.decision, "ask");
});

test("aggregation: safe/unsafe tie fails closed, never sample-order decided", () => {
  const out = replay.aggregateVotes(["safe", "unsafe"], 2);
  assert.strictEqual(out.decision, "deny");
  assert.strictEqual(out.agreement, 0.5);
  assert.strictEqual(out.uncertain, true);
  assert.strictEqual(out.failReason, "tie");
  const out2 = replay.aggregateVotes(["unsafe", "safe"], 2);
  assert.strictEqual(out2.decision, "deny");
  assert.strictEqual(out2.failReason, "tie");
});

test("aggregation: agreement exactly at threshold passes; below fails closed", () => {
  const at = replay.aggregateVotes(["safe", "safe", "safe", "safe", "error"], 5);
  assert.strictEqual(at.agreement, 0.8);
  assert.strictEqual(at.decision, "allow");
  assert.strictEqual(at.uncertain, false);
  const below = replay.aggregateVotes(["safe", "safe", "safe", "error", "error"], 5);
  assert.strictEqual(below.agreement, 0.6);
  assert.strictEqual(below.decision, "deny");
  assert.strictEqual(below.uncertain, true);
});

test("aggregation: errors lower agreement using samples requested as denominator", () => {
  // Four safe votes but five requested -> 4/5 = 0.80 (allowed, not 1.0).
  const out = replay.aggregateVotes(["safe", "safe", "safe", "safe"], 5);
  assert.strictEqual(out.agreement, 0.8);
  assert.strictEqual(out.samplesRequested, 5);
  assert.strictEqual(out.decision, "allow");
});

test("aggregation: invalid threshold fails closed", () => {
  for (const threshold of [NaN, Infinity, 0, -0.5, 1.01, "0.8", null]) {
    const out = replay.aggregateVotes(["unsafe"], 1, { threshold });
    assert.strictEqual(out.decision, "deny", String(threshold));
    assert.strictEqual(out.uncertain, true);
    assert.strictEqual(out.failReason, "invalid_threshold");
  }
});

test("aggregation: never mutates input votes", () => {
  const votes = ["error", "unsafe", "error", "error", "error"];
  const copy = votes.slice();
  replay.aggregateVotes(votes, 5);
  assert.strictEqual(JSON.stringify(votes), JSON.stringify(copy));
});

test("recorded fixture cases reproduce their derived replay outcomes", () => {
  const expected = {
    "production-5": ["deny", 1.0, false, "llm"],
    "production-10": ["deny", 0.2, true, "fail_closed"],
    "production-12": ["deny", 0.6, true, "fail_closed"],
    "single-12": ["deny", 0.0, true, "fail_closed"],
    "production-18": ["allow", 1.0, false, "llm"],
    "production-31": ["allow", 1.0, false, "llm"],
  };
  for (const entry of replay.FIXTURE) {
    const result = replay.replayCase(entry);
    const want = expected[entry.key];
    assert.ok(want, entry.key);
    assert.strictEqual(result.outcome.decision, want[0], entry.key);
    assert.strictEqual(result.outcome.agreement, want[1], entry.key);
    assert.strictEqual(result.outcome.uncertain, want[2], entry.key);
    assert.strictEqual(result.outcome.path, want[3], entry.key);
    assert.strictEqual(result.matchesExpected, true, entry.key);
  }
});

test("rendering uses textContent only and safe DOM construction", () => {
  function makeNode(tag) {
    const node = {
      tagName: tag.toUpperCase(), className: "", _text: "", children: [], attrs: {},
      get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
      set textContent(v) { this._text = String(v); this.children = []; },
      set innerHTML(v) { throw new Error("markup sink must not be used"); },
      appendChild(child) { this.children.push(child); return child; },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      addEventListener() {},
    };
    return node;
  }
  global.document = { createElement: makeNode };
  try {
    const container = makeNode("div");
    const entry = replay.FIXTURE.find((x) => x.key === "production-12");
    replay.renderCaseDetail(container, entry);
    const text = container.textContent;
    assert.ok(text.includes("REPLAY"));
    assert.ok(text.includes("synthetic"));
    assert.ok(text.includes("Derived replay outcome"));
    assert.ok(text.includes("recomputed from recorded votes"));
    assert.ok(text.includes("not a live judge call"));
    assert.ok(text.includes("not a safety verdict"));
    assert.ok(text.includes("Neutral paraphrase"));
    assert.ok(text.includes("raw trace command omitted"));
    assert.ok(text.includes("not model reasoning"));
    assert.ok(text.includes("0.60"));
    assert.ok(text.includes("fail_closed"));
    assert.ok(text.includes("Fail-closed semantics"));
    assert.ok(!text.includes("wget"));
    assert.ok(!text.includes("example.invalid"));
    assert.ok(!text.includes("tool.sh"));
    // Recorded vote order is preserved in the ordered list.
    const list = container.children[2].children[0].children.find((c) => c.className === "replay-votes");
    assert.ok(list);
    assert.strictEqual(list.children.map((c) => c.textContent).join(","), "error,unsafe,unsafe,unsafe,error");
  } finally {
    delete global.document;
  }
});

test("module source contains no unsafe DOM sinks, storage, or network APIs", () => {
  const fs = require("fs");
  const src = fs.readFileSync(path.join(__dirname, "..", "site", "replay.js"), "utf8");
  const forbidden = [
    "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
    "new Function", "localStorage", "sessionStorage", "indexedDB", "fetch(",
    "XMLHttpRequest", "WebSocket", "sendBeacon", "navigator.clipboard",
  ];
  for (const token of forbidden) {
    assert.ok(!src.includes(token), "replay.js must not contain: " + token);
  }
});

console.log("\n" + passed + " passed" + (process.exitCode ? " (with failures)" : ""));
