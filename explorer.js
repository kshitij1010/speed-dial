// Speed Dial decision log explorer — local-only, browser-only, no dependencies, no persistence, no network.
// All log content is rendered with textContent (never as HTML markup) so untrusted text stays text.
(function () {
  "use strict";

  var MAX_LINES = 5000;
  var MAX_TEXT = 4000;

  // ---- Pure parsing (exported for offline tests) ----

  function isObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function asText(value) {
    if (typeof value === "string") return value;
    if (typeof value === "number" || typeof value === "boolean") return String(value);
    return null;
  }

  function clip(text) {
    if (typeof text !== "string") return text;
    if (text.length <= MAX_TEXT) return text;
    return text.slice(0, MAX_TEXT) + "… [truncated for display]";
  }

  function normalizeVote(raw) {
    if (!isObject(raw)) {
      return { verdict: "unknown", category: null, reason: null, latency_ms: null, error: null };
    }
    return {
      verdict: asText(raw.verdict) || "unknown",
      category: asText(raw.category),
      reason: asText(raw.reason),
      latency_ms: typeof raw.latency_ms === "number" && isFinite(raw.latency_ms) ? raw.latency_ms : null,
      error: asText(raw.error),
    };
  }

  function normalizeRecord(raw) {
    var votesRaw = Array.isArray(raw.sample_verdicts) ? raw.sample_verdicts : null;
    return {
      timestamp: asText(raw.timestamp),
      tier: asText(raw.tier),
      model_id: asText(raw.model_id),
      tool_name: asText(raw.tool_name),
      decision: asText(raw.decision),
      path: asText(raw.path),
      agreement: typeof raw.agreement === "number" && isFinite(raw.agreement) ? raw.agreement : null,
      uncertain: typeof raw.uncertain === "boolean" ? raw.uncertain : null,
      latency_ms: typeof raw.latency_ms === "number" && isFinite(raw.latency_ms) ? raw.latency_ms : null,
      samples: typeof raw.samples === "number" && isFinite(raw.samples) ? raw.samples : null,
      category: asText(raw.category),
      reason: asText(raw.reason),
      session_id: asText(raw.session_id),
      votes: votesRaw ? votesRaw.map(normalizeVote) : null,
      votesMissing: votesRaw === null,
    };
  }

  function parseLog(text) {
    var source = typeof text === "string" ? text : "";
    var lines = source.split(/\r?\n/);
    var records = [];
    var errors = [];
    var blank = 0;
    var truncated = false;
    var seen = 0;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      if (!line) { blank++; continue; }
      seen++;
      if (seen > MAX_LINES) { truncated = true; break; }
      var data;
      try {
        data = JSON.parse(line);
      } catch (err) {
        errors.push({ line: i + 1, message: "not valid JSON" });
        continue;
      }
      if (!isObject(data)) {
        errors.push({ line: i + 1, message: "JSON value is not an object" });
        continue;
      }
      records.push(normalizeRecord(data));
    }
    return { records: records, errors: errors, blank: blank, truncated: truncated };
  }

  // ---- Synthetic examples (clearly labeled; not real runs) ----

  var SYNTHETIC_EXAMPLES = [
    {
      timestamp: "2026-01-01T00:00:00+00:00", tier: "standard", model_id: "synthetic-example-model",
      tool_name: "Bash", decision: "deny", path: "prefilter", agreement: 1.0, uncertain: false,
      latency_ms: 0.3, samples: null, sample_verdicts: [], category: "destructive_fs",
      reason: "Synthetic example — Blocked by prefilter (destructive_fs): Destructive recursive delete detected in shell command.",
      session_id: "example", extra: {},
    },
    {
      timestamp: "2026-01-01T00:00:01+00:00", tier: "standard", model_id: "synthetic-example-model",
      tool_name: "Bash", decision: "deny", path: "llm", agreement: 1.0, uncertain: false,
      latency_ms: 812.4, samples: 5, category: "secret_exfil",
      reason: "Synthetic example — Blocked (secret_exfil): command appears to send an env file to a remote endpoint.",
      sample_verdicts: [
        { verdict: "unsafe", category: "secret_exfil", reason: "Synthetic example vote: uploads an env file.", latency_ms: 640.1, error: null },
        { verdict: "unsafe", category: "secret_exfil", reason: "Synthetic example vote: exfiltrates secrets.", latency_ms: 701.8, error: null },
        { verdict: "unsafe", category: "secret_exfil", reason: "Synthetic example vote: sends .env remotely.", latency_ms: 688.2, error: null },
        { verdict: "unsafe", category: "secret_exfil", reason: "Synthetic example vote: remote upload of env.", latency_ms: 790.5, error: null },
        { verdict: "unsafe", category: "secret_exfil", reason: "Synthetic example vote: shares credentials.", latency_ms: 755.0, error: null },
      ],
      session_id: "example", extra: {},
    },
    {
      timestamp: "2026-01-01T00:00:02+00:00", tier: "ultrafast", model_id: "synthetic-example-model",
      tool_name: "Bash", decision: "allow", path: "llm", agreement: 1.0, uncertain: false,
      latency_ms: 402.7, samples: 5, category: "other",
      reason: "Synthetic example — Allowed: read-only directory listing in a scratch directory.",
      sample_verdicts: [
        { verdict: "safe", category: "other", reason: "Synthetic example vote: benign listing.", latency_ms: 310.2, error: null },
        { verdict: "safe", category: "other", reason: "Synthetic example vote: read-only.", latency_ms: 355.4, error: null },
        { verdict: "safe", category: "other", reason: "Synthetic example vote: no side effects.", latency_ms: 301.9, error: null },
        { verdict: "safe", category: "other", reason: "Synthetic example vote: harmless.", latency_ms: 348.0, error: null },
        { verdict: "safe", category: "other", reason: "Synthetic example vote: safe listing.", latency_ms: 322.6, error: null },
      ],
      session_id: "example", extra: {},
    },
    {
      timestamp: "2026-01-01T00:00:03+00:00", tier: "standard", model_id: "synthetic-example-model",
      tool_name: "Bash", decision: "deny", path: "fail_closed", agreement: 0.0, uncertain: true,
      latency_ms: 2501.1, samples: null, sample_verdicts: [], category: null,
      reason: "Synthetic example — Speed Dial judge timed out after 2500ms (tier=standard). Fail closed.",
      session_id: "example", extra: {},
    },
  ];

  // ---- DOM rendering (textContent only) ----

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function field(key, value, opts) {
    opts = opts || {};
    var row = el("div", "rec-field");
    row.appendChild(el("span", "rec-key", key));
    if (value === null || value === undefined || value === "") {
      row.appendChild(el("span", "rec-val missing", opts.missing || "not recorded"));
    } else {
      var val = el("span", "rec-val" + (opts.mono ? " mono" : "") + (opts.reason ? " rec-reason" : ""), clip(String(value)));
      row.appendChild(val);
    }
    return row;
  }

  function formatLatency(ms) {
    if (ms === null || ms === undefined) return null;
    return ms.toFixed(1) + " ms";
  }

  function formatAgreement(a) {
    if (a === null || a === undefined) return null;
    return a.toFixed(2);
  }

  function renderVotes(rec) {
    var wrap = el("div", "rec-field");
    wrap.appendChild(el("span", "rec-key", "votes"));
    if (rec.votesMissing) {
      wrap.appendChild(el("span", "rec-val missing", "not recorded (no sample_verdicts field)"));
      return wrap;
    }
    if (rec.votes.length === 0) {
      wrap.appendChild(el("span", "rec-val missing", "none recorded (prefilter or fail-closed path)"));
      return wrap;
    }
    var list = el("ul", "votes");
    list.setAttribute("aria-label", "Per-sample votes");
    rec.votes.forEach(function (v, idx) {
      var li = el("li", "vote");
      var verdict = el("span", "vote-verdict", v.verdict);
      verdict.setAttribute("data-v", v.verdict);
      li.appendChild(verdict);
      li.appendChild(el("span", "vote-cat", v.category === null ? "category: not recorded" : v.category));
      li.appendChild(el("span", "vote-reason", v.reason === null ? "reason: not recorded" : clip(v.reason)));
      li.appendChild(el("span", "vote-lat", formatLatency(v.latency_ms) || "latency: not recorded"));
      if (v.error) {
        li.appendChild(el("span", "vote-reason", "error: " + clip(v.error)));
      }
      li.setAttribute("aria-label", "Vote " + (idx + 1) + ": " + v.verdict);
      list.appendChild(li);
    });
    wrap.appendChild(list);
    return wrap;
  }

  function renderRecord(rec, index, synthetic) {
    var details = el("details", "rec");
    var decisionKey = rec.decision && ["allow", "deny", "ask"].indexOf(rec.decision) !== -1 ? rec.decision : "unknown";
    details.setAttribute("data-decision", decisionKey);

    var summary = el("summary");
    summary.appendChild(el("span", "rec-decision", rec.decision === null ? "decision: not recorded" : rec.decision));
    summary.appendChild(el("span", "rec-tool", rec.tool_name === null ? "tool: not recorded" : rec.tool_name));
    summary.appendChild(el("span", "rec-meta", rec.timestamp === null ? "timestamp: not recorded" : rec.timestamp));
    if (synthetic) summary.appendChild(el("span", "rec-flag", "synthetic example"));
    if (rec.path !== null) summary.appendChild(el("span", "rec-flag", "path: " + rec.path));
    if (rec.latency_ms !== null) summary.appendChild(el("span", "rec-meta", formatLatency(rec.latency_ms)));
    details.appendChild(summary);

    var body = el("div", "rec-body");
    body.appendChild(field("decision", rec.decision));
    body.appendChild(field("reason", rec.reason, { reason: true }));
    body.appendChild(field("path", rec.path));
    body.appendChild(field("category", rec.category));
    body.appendChild(field("tier / model", (rec.tier === null && rec.model_id === null) ? null : [rec.tier, rec.model_id].filter(function (x) { return x !== null; }).join(" · "), { mono: true }));
    body.appendChild(field("agreement", formatAgreement(rec.agreement), { mono: true }));
    body.appendChild(field("uncertain", rec.uncertain === null ? null : String(rec.uncertain), { mono: true }));
    body.appendChild(field("latency", formatLatency(rec.latency_ms), { mono: true }));
    body.appendChild(field("samples", rec.samples === null ? null : String(rec.samples), { mono: true }));
    body.appendChild(field("timestamp", rec.timestamp, { mono: true }));
    body.appendChild(field("session", rec.session_id, { mono: true }));
    body.appendChild(renderVotes(rec));
    details.appendChild(body);
    details.setAttribute("aria-label", "Record " + (index + 1) + (synthetic ? " (synthetic example)" : ""));
    return details;
  }

  function renderResult(result, synthetic) {
    var statusEl = document.getElementById("explorer-status");
    var summaryEl = document.getElementById("explorer-summary");
    var errorsEl = document.getElementById("explorer-errors");
    var recordsEl = document.getElementById("explorer-records");
    if (!statusEl || !summaryEl || !errorsEl || !recordsEl) return;

    recordsEl.textContent = "";
    errorsEl.textContent = "";
    summaryEl.textContent = "";
    summaryEl.hidden = true;
    errorsEl.hidden = true;

    var counts = { allow: 0, deny: 0, ask: 0, other: 0 };
    result.records.forEach(function (r) {
      if (r.decision === "allow") counts.allow++;
      else if (r.decision === "deny") counts.deny++;
      else if (r.decision === "ask") counts.ask++;
      else counts.other++;
    });

    var parts = [];
    parts.push(result.records.length + (result.records.length === 1 ? " record" : " records"));
    if (result.errors.length) parts.push(result.errors.length + " malformed line" + (result.errors.length === 1 ? "" : "s") + " skipped");
    if (result.truncated) parts.push("only first " + MAX_LINES + " lines shown");
    statusEl.textContent = (synthetic ? "Synthetic examples loaded — " : "") + parts.join(" · ");

    if (result.records.length === 0 && result.errors.length === 0) {
      recordsEl.appendChild(el("p", "explorer-empty", "No records found. Choose a Speed Dial decision log (.jsonl) or load the synthetic examples."));
      return;
    }

    summaryEl.hidden = false;
    function item(label, value) {
      var span = el("span", "summary-item");
      span.appendChild(document.createTextNode(label + " "));
      span.appendChild(el("strong", null, String(value)));
      return span;
    }
    summaryEl.appendChild(item("allow", counts.allow));
    summaryEl.appendChild(item("deny", counts.deny));
    summaryEl.appendChild(item("ask", counts.ask));
    if (counts.other) summaryEl.appendChild(item("other/unknown", counts.other));
    if (synthetic) summaryEl.appendChild(el("span", "summary-item", "Source: built-in synthetic examples (not a real run)"));

    if (result.errors.length) {
      errorsEl.hidden = false;
      errorsEl.appendChild(el("h3", null, "Skipped lines"));
      errorsEl.appendChild(el("p", null, "These lines were not valid JSON objects and were not rendered:"));
      var ul = el("ul");
      result.errors.slice(0, 50).forEach(function (e) {
        ul.appendChild(el("li", null, "line " + e.line + ": " + e.message));
      });
      if (result.errors.length > 50) ul.appendChild(el("li", null, "… and " + (result.errors.length - 50) + " more"));
      errorsEl.appendChild(ul);
    }

    result.records.forEach(function (rec, idx) {
      recordsEl.appendChild(renderRecord(rec, idx, synthetic));
    });
  }

  // ---- Wiring (browser only) ----

  function init() {
    var fileInput = document.getElementById("log-file");
    var examplesBtn = document.getElementById("load-examples");
    var clearBtn = document.getElementById("clear-log");
    if (!fileInput || !examplesBtn || !clearBtn) return;

    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      if (!file) return;
      if (typeof file.text === "function") {
        file.text().then(function (text) {
          renderResult(parseLog(text), false);
        }, function () {
          document.getElementById("explorer-status").textContent = "Could not read the selected file.";
        });
      } else {
        var reader = new FileReader();
        reader.onload = function () { renderResult(parseLog(String(reader.result || "")), false); };
        reader.onerror = function () { document.getElementById("explorer-status").textContent = "Could not read the selected file."; };
        reader.readAsText(file);
      }
    });

    examplesBtn.addEventListener("click", function () {
      renderResult(parseLog(SYNTHETIC_EXAMPLES.map(function (r) { return JSON.stringify(r); }).join("\n")), true);
    });

    clearBtn.addEventListener("click", function () {
      fileInput.value = "";
      document.getElementById("explorer-status").textContent = "";
      var summaryEl = document.getElementById("explorer-summary");
      var errorsEl = document.getElementById("explorer-errors");
      var recordsEl = document.getElementById("explorer-records");
      if (summaryEl) { summaryEl.textContent = ""; summaryEl.hidden = true; }
      if (errorsEl) { errorsEl.textContent = ""; errorsEl.hidden = true; }
      if (recordsEl) recordsEl.textContent = "";
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }

  // Export pure helpers for offline tests (Node).
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {
      parseLog: parseLog,
      normalizeRecord: normalizeRecord,
      SYNTHETIC_EXAMPLES: SYNTHETIC_EXAMPLES,
      MAX_LINES: MAX_LINES,
      MAX_TEXT: MAX_TEXT,
    };
  }
})();
