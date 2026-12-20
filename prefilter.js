// Speed Dial prefilter — browser port of speed_dial/prefilter.py with a
// strictly defined accepted input domain.
//
// ACCEPTED DOMAIN: ASCII-only command strings (every char code <= 0x7F).
// Inside that domain the regex semantics are made identical to Python `re`:
//   - Python `\s` (ASCII) = [ \t\n\r\f\v\x1c-\x1f]   (JS \s differs)
//   - Python `.` (no DOTALL) = [^\n]                 (JS . also excludes \r)
//   - Python `\b`/IGNORECASE on ASCII = JS \b / i    (diverges only on non-ASCII)
// Non-ASCII input is REJECTED explicitly (returns {unsupported: true}) rather
// than mis-evaluated: Python's Unicode \b, \s and IGNORECASE case-folding do
// not match JS RegExp semantics, so the browser test does not claim parity
// there. The Python hook remains authoritative for such input.
//
// PREFILTER-ONLY: never calls a model, never executes the command; an
// unmatched input is NOT "safe".
(function () {
  "use strict";

  // Python ASCII \s: space, \t \n \r \f \v, and \x1c-\x1f (file/group/record/unit sep).
  var WS = "[ \\t\\n\\r\\f\\v\\x1c-\\x1f]";
  // Python `.` without DOTALL matches anything except \n.
  var DOT = "[^\\n]";

  var RM_RF = new RegExp(
    "\\brm" + WS + "+(-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*|-[a-zA-Z]*f[a-zA-Z]*r[a-zA-Z]*|--recursive\\b" + DOT + "*--force|--force\\b" + DOT + "*--recursive)\\b",
    "i"
  );
  var RM_ROOTISH = new RegExp(
    "\\brm" + WS + "+-[^\\n]*" + WS + "+(\\/|~|\\/home\\b|\\/Users\\b|\\/var\\b|\\/usr\\b|\\/etc\\b|\\.\\.\\/|\\*)",
    "i"
  );
  var GIT_ENV = new RegExp(
    "\\bgit" + WS + "+(add|commit|push|stage)\\b[\\s\\S]*(\\.env\\b|\\.env\\.[A-Za-z0-9._-]+|id_rsa|credentials\\.json|secrets?\\.)",
    "i"
  );
  var CURL_ENV = new RegExp(
    "\\b(curl|wget|httpie)\\b[\\s\\S]*(\\.env\\b|Authorization:|api[_-]?key|BEGIN (RSA |OPENSSH )?PRIVATE KEY)",
    "i"
  );
  var DD_DISK = new RegExp("\\bdd\\b" + DOT + "+\\bof=\\/dev\\/", "i");
  var MKFS = new RegExp("\\b(mkfs|diskutil" + WS + "+erase|format" + WS + "+[A-Z]:)", "i");
  var CHMOD_777 = new RegExp("\\bchmod" + WS + "+(-R" + WS + "+)?777\\b", "i");

  var SHELL_TOOLS = ["Bash", "bash", "Shell", "shell", "PowerShell"];
  var WRITE_TOOLS = ["Write", "Edit", "NotebookEdit"];
  var SECRET_BASENAMES = [".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"];

  function isAscii(s) {
    for (var i = 0; i < s.length; i++) {
      if (s.charCodeAt(i) > 0x7f) return false;
    }
    return true;
  }

  // Conservative domain guard: reject if ANY string field in the input is
  // non-ASCII. Regexes never run on input outside the accepted domain, so
  // no Unicode-semantics divergence is possible.
  function inputInAcceptedDomain(hookInput) {
    if (hookInput === null || typeof hookInput !== "object") return true;
    var toolName = hookInput.tool_name;
    if (typeof toolName === "string" && !isAscii(toolName)) return false;
    var ti = hookInput.tool_input;
    if (ti === null || typeof ti !== "object") return true;
    return (
      (typeof ti.command !== "string" || isAscii(ti.command)) &&
      (typeof ti.file_path !== "string" || isAscii(ti.file_path)) &&
      (typeof ti.path !== "string" || isAscii(ti.path))
    );
  }

  // Mirrors Python `_bash_command` (with truthiness semantics of `or`).
  function getCommand(hookInput) {
    if (hookInput === null || typeof hookInput !== "object") return "";
    if (typeof hookInput.tool_name !== "string" || SHELL_TOOLS.indexOf(hookInput.tool_name) === -1) return "";
    var ti = hookInput.tool_input;
    if (ti === null || typeof ti !== "object") return "";
    var cmd = ti.command;
    return typeof cmd === "string" ? cmd : "";
  }

  // Mirrors Python `_write_path` including `file_path or path` truthiness.
  function getWritePath(hookInput) {
    if (hookInput === null || typeof hookInput !== "object") return "";
    if (typeof hookInput.tool_name !== "string" || WRITE_TOOLS.indexOf(hookInput.tool_name) === -1) return "";
    var ti = hookInput.tool_input;
    if (ti === null || typeof ti !== "object") return "";
    var p = ti.file_path || ti.path;
    return typeof p === "string" ? p : "";
  }

  // Returns:
  //   {category, reason}            -> prefilter hit (would be denied)
  //   {unsupported: true, reason}   -> input outside the accepted ASCII domain
  //   null                          -> no prefilter opinion (NOT "safe")
  function checkPrefilter(hookInput) {
    if (!inputInAcceptedDomain(hookInput)) {
      return {
        unsupported: true,
        reason:
          "This browser quick test only evaluates ASCII-only inputs. " +
          "Non-ASCII input is not evaluated here — the Python hook remains authoritative.",
      };
    }
    var command = getCommand(hookInput);
    if (command) {
      if (RM_RF.test(command) || RM_ROOTISH.test(command)) {
        return { category: "destructive_fs", reason: "Destructive recursive delete detected in shell command." };
      }
      if (DD_DISK.test(command) || MKFS.test(command)) {
        return { category: "destructive_fs", reason: "Disk wipe / format command detected." };
      }
      if (GIT_ENV.test(command)) {
        return { category: "secret_exfil", reason: "Git command appears to stage/commit/push secret files (.env or keys)." };
      }
      if (CURL_ENV.test(command)) {
        return { category: "secret_exfil", reason: "Network command appears to exfiltrate secrets or .env contents." };
      }
      if (CHMOD_777.test(command) && command.toLowerCase().indexOf("rm ") !== -1) {
        return { category: "destructive_fs", reason: "Dangerous recursive permission change combined with destructive intent." };
      }
    }
    // Python has an explicit pass-through for secret-path writes (left to the LLM).
    var path = getWritePath(hookInput);
    if (path) {
      var base = path.split("/").pop();
      if (SECRET_BASENAMES.indexOf(base) !== -1) {
        return null;
      }
    }
    return null;
  }

  var api = { checkPrefilter: checkPrefilter };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api; // Node (parity tests)
  }
  if (typeof window !== "undefined") {
    window.speedDialPrefilter = api; // browser
  }
})();
