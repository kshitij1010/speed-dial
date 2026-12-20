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

  document.querySelectorAll(".copy").forEach(function (button) {
    button.addEventListener("click", function () {
      var targetId = button.getAttribute("data-copy");
      var target = targetId ? document.getElementById(targetId) : null;
      if (!target) return;
      copyText(target.textContent || "").then(function (ok) {
        if (ok) {
          var original = button.textContent;
          button.textContent = "Copied";
          var block = button.closest(".code-block");
          var title = block ? block.querySelector(".code-title") : null;
          announce("Copied " + (title ? title.textContent.toLowerCase() : "command") + " to clipboard.");
          window.setTimeout(function () { button.textContent = original; }, 1800);
        } else {
          announce("Could not copy automatically — select the text and copy it manually.");
        }
      });
    });
  });
})();
