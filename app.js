// Speed Dial field note — path tabs (ARIA tabs pattern) + copy buttons. No dependencies, no tracking.
(function () {
  "use strict";

  /* ---- Tabs: roving tabindex, ArrowLeft/Right/Home/End, click ---- */
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  var panels = tabs.map(function (tab) {
    return document.getElementById(tab.getAttribute("aria-controls"));
  });

  function activate(index, focus) {
    tabs.forEach(function (tab, i) {
      var selected = i === index;
      tab.setAttribute("aria-selected", selected ? "true" : "false");
      tab.tabIndex = selected ? 0 : -1;
      var panel = panels[i];
      if (panel) panel.hidden = !selected;
    });
    if (focus && tabs[index]) tabs[index].focus();
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { activate(i, false); });
    tab.addEventListener("keydown", function (event) {
      var key = event.key;
      var next = null;
      if (key === "ArrowRight") next = (i + 1) % tabs.length;
      else if (key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
      else if (key === "Home") next = 0;
      else if (key === "End") next = tabs.length - 1;
      if (next !== null) {
        event.preventDefault();
        activate(next, true);
      }
    });
  });

  /* ---- Copy buttons ---- */
  var statusEl = document.getElementById("copy-status");
  var resetTimer = null;

  function announce(message) {
    if (!statusEl) return;
    statusEl.textContent = message;
    if (resetTimer) window.clearTimeout(resetTimer);
    resetTimer = window.setTimeout(function () { statusEl.textContent = ""; }, 3000);
  }

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
    document.body.removeChild(ta);
    return ok;
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).then(
        function () { return true; },
        function () { return fallbackCopy(text); }
      );
    }
    return Promise.resolve(fallbackCopy(text));
  }

  /* ---- Prefilter quick test (browser-only, prefilter-only) ---- */
  function initQuickTest() {
    var input = document.getElementById("qt-command");
    var result = document.getElementById("qt-result");
    var samples = document.querySelectorAll(".qt-sample");
    if (!input || !result || typeof window.speedDialPrefilter === "undefined") return;

    function el(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = String(text);
      return node;
    }

    function render() {
      var command = input.value || "";
      var hit = null;
      if (command.trim()) {
        hit = window.speedDialPrefilter.checkPrefilter({
          tool_name: "Bash",
          tool_input: { command: command },
        });
      }
      result.textContent = "";
      result.className = "qt-result";
      if (!command.trim()) {
        result.classList.add("qt-noinput");
        result.textContent = "Enter a command or pick a sample to check it with the prefilter rules.";
        return;
      }
      if (hit && hit.unsupported) {
        result.classList.add("qt-unsupported");
        result.appendChild(el("span", "qt-key", "decision"));
        result.appendChild(el("span", "qt-val qt-val-none", "not evaluated here"));
        result.appendChild(el("span", "qt-key", "reason"));
        result.appendChild(el("span", "qt-val qt-reason", hit.reason));
        return;
      }
      if (hit) {
        result.classList.add("qt-hit");
        result.appendChild(el("span", "qt-key", "decision"));
        result.appendChild(el("span", "qt-val qt-val-deny", "would be denied"));
        result.appendChild(el("span", "qt-key", "path"));
        result.appendChild(el("span", "qt-val", "prefilter"));
        result.appendChild(el("span", "qt-key", "category"));
        result.appendChild(el("span", "qt-val", hit.category));
        result.appendChild(el("span", "qt-key", "reason"));
        result.appendChild(el("span", "qt-val qt-reason", hit.reason));
      } else {
        result.classList.add("qt-miss");
        result.appendChild(el("span", "qt-key", "decision"));
        result.appendChild(el("span", "qt-val qt-val-none", "no prefilter match"));
        result.appendChild(el("span", "qt-key", "path"));
        result.appendChild(el("span", "qt-val", "not decided here"));
        result.appendChild(el("span", "qt-key", "reason"));
        result.appendChild(el("span", "qt-val qt-reason",
          "The prefilter has no opinion on this command. That does not mean it is safe — " +
          "in the full product this call may go to the model judge, which this page does not include."));
      }
    }

    input.addEventListener("input", render);
    samples.forEach(function (button) {
      button.addEventListener("click", function () {
        input.value = button.getAttribute("data-sample") || "";
        render();
        input.focus();
      });
    });
    render(); // initial state for the default sample
  }

  initQuickTest();
})();
