"""Config loading tests."""

from __future__ import annotations

from speed_dial.config import load_settings


def test_tier_aliases(monkeypatch):
    monkeypatch.setenv("SPEED_DIAL_TIER", "ultra-fast")
    s = load_settings()
    assert s.tier == "ultrafast"
    assert "ultrafast" in s.model_id


def test_force_llm_env_overrides_toml(tmp_path, monkeypatch):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[judge]\nforce_llm = true\n")
    monkeypatch.delenv("SPEED_DIAL_FORCE_LLM", raising=False)
    assert load_settings(cfg).force_llm is True
    monkeypatch.setenv("SPEED_DIAL_FORCE_LLM", "0")
    assert load_settings(cfg).force_llm is False
    monkeypatch.setenv("SPEED_DIAL_FORCE_LLM", "yes")
    assert load_settings(cfg).force_llm is True


def test_samples_clamped(monkeypatch):
    monkeypatch.setenv("SPEED_DIAL_SAMPLES", "9")
    s = load_settings()
    assert s.samples == 5
    monkeypatch.setenv("SPEED_DIAL_SAMPLES", "1")
    s = load_settings()
    assert s.samples == 3
