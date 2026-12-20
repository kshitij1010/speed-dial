// Python <-> JS prefilter parity test. Runs the real Python prefilter via a
// generated JSON verdict file and the real JS port in-process, then requires
// identical hit/miss + category for every corpus case. No network, no secrets.
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const ROOT = path.join(__dirname, "..");
const prefilter = require(path.join(ROOT, "site", "prefilter.js"));
const corpus = JSON.parse(fs.readFileSync(path.join(__dirname, "prefilter_corpus.json"), "utf8")).cases;

// 1) Python verdicts: prefer a pre-generated verdicts file (written by the
// pytest wrapper tests/test_prefilter_parity.py), else derive them via a
// python3 subprocess. Generating the file from pytest keeps this script
// usable both standalone (outside sandbox) and under pytest.
const verdictsFile = path.join(__dirname, "prefilter_py_verdicts.json");
let pyVerdicts;
if (fs.existsSync(verdictsFile)) {
  pyVerdicts = JSON.parse(fs.readFileSync(verdictsFile, "utf8"));
} else {
  const pyScript = `
import json, sys
sys.path.insert(0, ${JSON.stringify(ROOT)})
from speed_dial.prefilter import check_prefilter
from speed_dial.types import HookRequest
corpus = json.load(open(sys.argv[1]))["cases"]
out = []
for case in corpus:
    hi = case["hook_input"]
    if hi is None or not isinstance(hi, dict):
        out.append({"name": case["name"], "python": None}); continue
    tool_input = hi.get("tool_input")
    if not isinstance(tool_input, dict): tool_input = {}
    req = HookRequest(
        raw={}, tool_name=str(hi.get("tool_name") or ""),
        tool_input=tool_input, cwd="", session_id="",
    )
    hit = check_prefilter(req)
    out.append({"name": case["name"], "python": None if hit is None else {"category": hit.category, "reason": hit.reason}})
json.dump(out, open(sys.argv[2], "w"))
`;
  const tmpDir = fs.mkdtempSync(path.join(require("os").tmpdir(), "sd-parity-"));
  const pyOutPath = path.join(tmpDir, "py-verdicts.json");
  const scriptPath = path.join(tmpDir, "run_py.py");
  fs.writeFileSync(scriptPath, pyScript);
  const py = process.env.PYTEST_PYTHON || "python3";
  // NOTE: Node's execFileSync timeout is in MILLISECONDS. Python interpreter
  // startup alone can take ~50-200ms (more under parallel node --test runs),
  // so a small value races and kills the child with ETIMEDOUT/SIGTERM.
  try {
    execFileSync(py, [scriptPath, path.join(__dirname, "prefilter_corpus.json"), pyOutPath], {
      timeout: 60_000,
    });
  } catch (err) {
    throw new Error(
      "failed to run the Python prefilter for parity comparison " +
        `(command: ${py}; ${err && err.code ? err.code : "error"}): ${err && err.message ? err.message : err}`
    );
  }
  pyVerdicts = JSON.parse(fs.readFileSync(pyOutPath, "utf8"));
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

let passed = 0;
let failures = 0;
for (const case_ of corpus) {
  const pyHit = pyVerdicts.find((v) => v.name === case_.name).python;
  const jsHit = prefilter.checkPrefilter(case_.hook_input);
  const pyMatch = pyHit !== null;
  const jsMatch = jsHit !== null;
  let ok = pyMatch === jsMatch;
  if (ok && pyMatch) ok = pyHit.category === jsHit.category;
  if (ok) {
    // Also sanity-check the corpus's own expectation.
    if (pyMatch !== case_.hit) {
      console.error(`CORPUS MISMATCH ${case_.name}: corpus expects hit=${case_.hit}, both implementations say hit=${pyMatch}`);
      failures++;
      continue;
    }
    passed++;
  } else {
    failures++;
    console.error(
      `PARITY FAIL ${case_.name}: python=${JSON.stringify(pyHit)} js=${JSON.stringify(jsHit)}`
    );
  }
}
// 2) Static guards: never treat unmatched as safe; labeling present in HTML.
const html = fs.readFileSync(path.join(ROOT, "site", "index.html"), "utf8");
assert.ok(html.includes("prefilter-only"), "quick test must be labeled prefilter-only");
assert.ok(/not[\s\S]{0,40}safe/i.test(html) || html.includes("does not mean safe"), "unmatched-input disclaimer present");
assert.ok(html.includes("quicktest"), "quick test controls present");
assert.ok(html.includes('src="prefilter.js"'), "prefilter.js referenced");

console.log(`\n${passed} passed, ${failures} failed (of ${corpus.length} corpus cases)`);
process.exitCode = failures ? 1 : 0;
