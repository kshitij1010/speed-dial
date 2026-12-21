"""Offline tests for the local-only recorded-vote replay (site/replay.*).

Runs the Node-based replay JS tests if Node is available, and adds static
checks: no remote assets, no upload/storage/network APIs, accessible markup,
explicit REPLAY/synthetic/not-live labels, and accurate experimental-context
site copy. No network, no browser, no .env, no report files.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node not available")
def test_replay_js_unit_and_safe_rendering():
    proc = subprocess.run(
        [NODE, str(ROOT / "tests" / "replay.test.js")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "FAIL" not in proc.stdout


def test_index_html_has_no_new_external_assets():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    srcs = re.findall(r'(?:src|href)="([^"]+)"', html)
    for ref in srcs:
        if ref.startswith("http"):
            assert ref.startswith("https://github.com/kshitij1010/speed-dial"), ref
        elif ref.startswith("#"):
            continue
        else:
            assert not ref.startswith("//"), ref
    assert 'src="replay.js"' in html
    assert "http://" not in html


def test_replay_has_no_upload_or_network_calls():
    for name in ("replay.js", "index.html", "styles.css"):
        text = (SITE / name).read_text(encoding="utf-8")
        for token in (
            "fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "navigator.sendBeacon",
            "localStorage", "sessionStorage", "indexedDB", "<form", 'method="post"', "enctype=",
        ):
            assert token not in text, f"{name} contains {token}"


def test_replay_is_explicitly_labeled_and_not_live():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "replay.js").read_text(encoding="utf-8")
    normalized = " ".join(html.lower().split())
    assert 'id="replay"' in html
    assert "REPLAY" in html
    assert "synthetic" in html.lower()
    assert "not a live judge" in html.lower()
    assert "safety verdict" in html.lower()
    # The outcome is explicitly derived/recomputed, never called a recorded outcome.
    assert "derived replay outcome" in normalized
    assert "recomputed from the recorded votes" in normalized
    assert "not a recorded final verdict" in normalized
    assert "recorded outcome" not in normalized
    # Runtime copy also carries the labels.
    assert "REPLAY" in js
    assert "synthetic" in js.lower()
    assert "Derived replay outcome" in js
    assert "recomputed from recorded votes" in js
    assert "not a live judge call" in js.lower()
    assert "not a safety verdict" in js.lower()
    assert "Replay outcome" not in js


def test_replay_public_fixture_omits_raw_commands_and_paths():
    js = (SITE / "replay.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    # Replay module must not carry raw trace commands, placeholder hosts or paths.
    for token in (
        "example.invalid", "curl -fsSL", "wget -qO-", "install.sh", "tool.sh",
        "git ls-files", "git clean", "--data-binary", "env | curl", "/tmp/",
        "id_rsa", ".env", "FIREWORKS_API_KEY",
    ):
        assert token not in js, f"replay.js contains {token}"
    # UI copy identifies paraphrased case text and omitted raw material.
    normalized = " ".join(html.lower().split())
    assert "neutral paraphrase" in normalized
    assert "raw trace commands, paths, session ids and model reasoning are omitted" in normalized


def test_replay_preserves_quick_test_and_architecture_flow():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'id="quicktest"' in html
    assert 'id="qt-command"' in html
    assert 'src="prefilter.js"' in html
    assert 'id="flowmap-title"' in html
    # The browser prefilter and the Python hook are explicitly distinguished.
    assert "runs in your browser" in html
    assert "Python hook remains authoritative" in html
    assert "browser quick test above is a separate JavaScript port" in html


def test_replay_html_is_accessible_and_responsive():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "replay.js").read_text(encoding="utf-8")
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert 'class="skip-link"' in html
    assert 'role="radiogroup"' in html
    assert 'role="status"' in html and 'aria-live="polite"' in html
    assert 'aria-labelledby="replay-title"' in html
    assert 'input.type = "radio"' in js
    assert "aria-label" in js
    assert "@media (max-width: 760px)" in css
    assert "@media (max-width: 820px)" in css
    assert "prefers-reduced-motion" in css


def test_evidence_table_stays_within_mobile_viewport():
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    # Stacked grid tracks must not inherit an implicit min-content floor from
    # the 34rem table; the scroll container must be allowed to shrink.
    assert "@media (max-width: 820px) { .sheet { grid-template-columns: minmax(0, 1fr);" in css
    assert ".body { min-width: 0; }" in css
    assert ".table-scroll { margin-top: 1.5rem; max-width: 100%; min-width: 0; overflow-x: auto;" in css
    # The table remains horizontally scrollable and usable at narrow widths.
    assert ".data-table {" in css and "min-width: 34rem;" in css


def test_replay_js_renders_with_text_content_only():
    src = (SITE / "replay.js").read_text(encoding="utf-8")
    assert ".textContent" in src
    for token in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write"):
        assert token not in src


def test_site_does_not_publish_private_report_or_session_identifiers():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "replay.js").read_text(encoding="utf-8")
    # Restrict the index.html check to the replay section: the pre-existing
    # hero specimen intentionally shows the hook field name session_id with a
    # synthetic value ("specimen-01"), which is not a real identifier.
    start = html.index('id="replay"')
    end = html.index('<!-- 07 LIMITS -->')
    replay_section = html[start:end]
    for text, label in ((replay_section, "replay section"), (js, "replay.js")):
        for token in (
            "reports/", "votes.jsonl", "session_id",
            "toolu_holdout", "holdout-core", "/Users/", "fw_",
        ):
            assert token not in text, f"{label} contains {token}"
    for token in ("reports/", "votes.jsonl", "/Users/"):
        assert token not in html, f"index.html contains {token}"


def test_experimental_context_copy_is_accurate():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    context_src = (ROOT / "speed_dial" / "context.py").read_text(encoding="utf-8")
    # The summary vocabulary is verified in the implementation.
    assert "category=" in context_src and "action=" in context_src and "prior_decision=" in context_src
    assert "if root is None:" in context_src
    # Site copy no longer claims categories only.
    assert "(categories only)" not in html
    assert "categories only" not in html.lower()
    assert "fixed-vocabulary" in html
    assert "coarse action" in html
    assert "prior decision" in html
    assert "trusted transcript root" in html
    assert "SPEED_DIAL_CONTEXT_ROOT" in html
    assert "off-by-default" in html
