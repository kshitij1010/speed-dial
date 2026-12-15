"""Load Speed Dial config from TOML + environment (stub)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from speed_dial.types import Tier

_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_TOML = _ROOT / "config" / "default.toml"


@dataclass(frozen=True)
class Settings:
    tier: Tier
    samples: int
    agreement_threshold: float
    timeout_ms: int
    model_ultrafast: str
    model_standard: str
    api_base_url: str
    latency_log: str
    api_key_env: str = "FIREWORKS_API_KEY"

    @property
    def model_id(self) -> str:
        if self.tier == "ultrafast":
            return self.model_ultrafast
        return self.model_standard


def load_settings() -> Settings:
    """
    Return settings with env overrides.

    Full TOML parse lands with implementation. For now, env + hard defaults
    matching config/default.toml so the skeleton stays import-safe without
    requiring a TOML dependency path on every Python.
    """
    tier = os.getenv("SPEED_DIAL_TIER", "standard").strip().lower()
    if tier not in ("ultrafast", "standard"):
        tier = "standard"

    return Settings(
        tier=tier,  # type: ignore[arg-type]
        samples=int(os.getenv("SPEED_DIAL_SAMPLES", "3")),
        agreement_threshold=float(os.getenv("SPEED_DIAL_AGREEMENT_THRESHOLD", "0.67")),
        timeout_ms=int(os.getenv("SPEED_DIAL_TIMEOUT_MS", "800")),
        model_ultrafast=os.getenv(
            "SPEED_DIAL_MODEL_ULTRAFAST",
            "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast",
        ),
        model_standard=os.getenv(
            "SPEED_DIAL_MODEL_STANDARD",
            "accounts/fireworks/models/deepseek-v4p1-flash-1017",
        ),
        api_base_url=os.getenv(
            "FIREWORKS_API_BASE",
            "https://api.fireworks.ai/inference/v1",
        ),
        latency_log=os.getenv("SPEED_DIAL_LATENCY_LOG", "./logs/latency.jsonl"),
    )


# Reserved for implementation: merge _DEFAULT_TOML when present.
DEFAULT_CONFIG_PATH = _DEFAULT_TOML
