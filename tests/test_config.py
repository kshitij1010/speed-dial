"""Config loading tests."""

from __future__ import annotations

from speed_dial.config import load_settings


def test_tier_aliases(monkeypatch):
    monkeypatch.setenv("SPEED_DIAL_TIER", "ultra-fast")
    s = load_settings()
    assert s.tier == "ultrafast"
    assert "ultrafast" in s.model_id


def test_samples_clamped(monkeypatch):
    monkeypatch.setenv("SPEED_DIAL_SAMPLES", "9")
    s = load_settings()
    assert s.samples == 5
    monkeypatch.setenv("SPEED_DIAL_SAMPLES", "1")
    s = load_settings()
    assert s.samples == 3
