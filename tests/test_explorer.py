"""Offline tests for the local decision-log explorer (site/explorer.*).

Runs the Node-based JS tests if Node is available, and adds static checks:
no remote assets, no upload/storage/network APIs, accessible markup basics.
No network, no browser, no .env.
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
def test_explorer_js_unit_and_safe_rendering():
    proc = subprocess.run(
        [NODE, str(ROOT / "tests" / "explorer.test.js")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "FAIL" not in proc.stdout


def test_explorer_html_has_no_external_assets():
    html = (SITE / "explorer.html").read_text(encoding="utf-8")
    # Only same-site relative assets and the repo link.
    srcs = re.findall(r'(?:src|href)="([^"]+)"', html)
    for ref in srcs:
        if ref.startswith("http"):
            assert ref.startswith("https://github.com/kshitij1010/speed-dial"), ref
        elif ref.startswith("#"):
            continue
        else:
            assert not ref.startswith("//"), ref
    assert "http://" not in html


def test_explorer_has_no_upload_or_network_calls():
    for name in ("explorer.js", "explorer.html", "explorer.css"):
        text = (SITE / name).read_text(encoding="utf-8")
        for token in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "navigator.sendBeacon", "localStorage", "sessionStorage", "indexedDB", "<form", "method=\"post\"", "enctype="):
            assert token not in text, f"{name} contains {token}"


def test_explorer_html_is_accessible_and_explicitly_local():
    html = (SITE / "explorer.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert 'class="skip-link"' in html
    assert 'role="status"' in html and 'aria-live="polite"' in html
    assert 'for="log-file"' in html  # label wired to the file input
    assert 'id="log-file"' in html
    assert 'type="file"' in html
    assert "never uploaded" in html
    assert "not a protection tool" in html.lower()
    assert "Synthetic examples" in html
    # Keyboard: native input, button and details/summary elements only (no custom div-buttons).
    assert "<button" in html
    assert "tabindex=\"-1\"" not in html


def test_explorer_js_renders_with_text_content_only():
    src = (SITE / "explorer.js").read_text(encoding="utf-8")
    assert ".textContent" in src
    assert "innerHTML" not in src
    assert "outerHTML" not in src
    assert "insertAdjacentHTML" not in src
    assert "eval(" not in src


def test_explorer_synthetic_examples_labeled():
    src = (SITE / "explorer.js").read_text(encoding="utf-8")
    assert "Synthetic example" in src
    assert "not recorded" in src


def test_landing_page_links_to_explorer():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'href="explorer.html"' in html
