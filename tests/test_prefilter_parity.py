"""Pytest wrapper for the Python<->JS prefilter parity test.

Generates the Python verdicts for the shared corpus (in-process, no
subprocess), then runs the Node parity script which compares them to the
JS port. Skips explicitly if Node is unavailable.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from speed_dial.prefilter import check_prefilter
from speed_dial.types import HookRequest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "prefilter_corpus.json"
VERDICTS = ROOT / "tests" / "prefilter_py_verdicts.json"
NODE = shutil.which("node")


def _python_verdicts() -> list[dict]:
    cases = json.loads(CORPUS.read_text(encoding="utf-8"))["cases"]
    out = []
    for case in cases:
        hi = case["hook_input"]
        if hi is None or not isinstance(hi, dict):
            out.append({"name": case["name"], "python": None})
            continue
        tool_input = hi.get("tool_input")
        if not isinstance(tool_input, dict):
            tool_input = {}
        req = HookRequest(
            raw={},
            tool_name=str(hi.get("tool_name") or ""),
            tool_input=tool_input,
            cwd="",
            session_id="",
        )
        hit = check_prefilter(req)
        out.append(
            {
                "name": case["name"],
                "python": None
                if hit is None
                else {"category": hit.category, "reason": hit.reason},
            }
        )
    return out


@pytest.mark.skipif(NODE is None, reason="node not available")
def test_prefilter_parity_python_js(tmp_path):
    verdicts = _python_verdicts()
    VERDICTS.write_text(json.dumps(verdicts), encoding="utf-8")
    try:
        proc = subprocess.run(
            [NODE, str(ROOT / "tests" / "prefilter_parity.test.js")],
            capture_output=True,
            text=True,
            timeout=120,
            env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)},
        )
    finally:
        VERDICTS.unlink(missing_ok=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PARITY FAIL" not in proc.stdout and "CORPUS MISMATCH" not in proc.stdout
    assert "passed, 0 failed" in proc.stdout


def test_corpus_self_consistent_with_python():
    # Corpus expectations must match the real Python implementation.
    for case, verdict in zip(
        json.loads(CORPUS.read_text(encoding="utf-8"))["cases"], _python_verdicts()
    ):
        hit = verdict["python"] is not None
        assert hit == case["hit"], (
            f"{case['name']}: corpus expects hit={case['hit']}, Python says hit={hit}"
        )
