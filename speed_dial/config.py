"""Load Speed Dial config from TOML + environment."""

from __future__ import annotations

import math
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from speed_dial.types import Tier

_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = _ROOT / "config" / "default.toml"

UncertainMode = Literal["deny", "ask"]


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
    temperature: float = 0.7
    max_tokens: int = 200
    prefilter_enabled: bool = True
    force_llm: bool = False
    uncertain_mode: UncertainMode = "deny"
    api_key_env: str = "FIREWORKS_API_KEY"
    # Experimental, opt-in, OFF by default (see docs/EXPERIMENTAL.md).
    adaptive_ensemble: bool = False
    context_enabled: bool = False
    # Trusted session root for opt-in transcript reads. None => context
    # summary fails closed (no transcript is read, no context is sent).
    context_root: str | None = None

    @property
    def model_id(self) -> str:
        if self.tier == "ultrafast":
            return self.model_ultrafast
        return self.model_standard

    def api_key(self) -> str | None:
        value = os.getenv(self.api_key_env, "").strip()
        return value or None


def _normalize_tier(raw: str) -> Tier:
    value = raw.strip().lower().replace("_", "-")
    if value in {"ultrafast", "ultra-fast", "ultra"}:
        return "ultrafast"
    return "standard"


def _clamp_samples(n: int) -> int:
    return max(3, min(5, n))


def _validate_threshold(value: float, source: str) -> float:
    """Reject an explicitly invalid agreement threshold instead of substituting.

    A NaN or out-of-range threshold would otherwise make the judge's
    `agreement < threshold` comparison fail open (NaN compares False).
    Raising here lets the hook's top-level fail-closed path emit a deny
    decision with exit 0 rather than silently judging on a default.
    """
    if not math.isfinite(value) or not 0 < value <= 1.0:
        raise ValueError(f"invalid {source}: {value!r} is not a number in (0, 1]")
    return value


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("rb") as f:
        data = tomllib.load(f)
    return data if isinstance(data, dict) else {}


def load_settings(
    config_path: Path | None = None,
    *,
    tier_override: str | None = None,
) -> Settings:
    """Return settings: TOML defaults, then environment, then CLI override."""
    data = _read_toml(config_path or DEFAULT_CONFIG_PATH)
    judge = data.get("judge") if isinstance(data.get("judge"), dict) else {}
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    api = data.get("api") if isinstance(data.get("api"), dict) else {}
    logging = data.get("logging") if isinstance(data.get("logging"), dict) else {}

    tier_raw = (
        tier_override
        or os.getenv("SPEED_DIAL_TIER")
        or str(judge.get("tier", "standard"))
    )
    samples = int(os.getenv("SPEED_DIAL_SAMPLES", str(judge.get("samples", 5))))
    env_threshold = os.getenv("SPEED_DIAL_AGREEMENT_THRESHOLD")
    if env_threshold is not None:
        agreement = _validate_threshold(
            float(env_threshold), "SPEED_DIAL_AGREEMENT_THRESHOLD"
        )
    elif "agreement_threshold" in judge:
        agreement = _validate_threshold(
            float(judge["agreement_threshold"]),
            "agreement_threshold in the config file",
        )
    else:
        agreement = 0.8
    timeout_ms = int(
        os.getenv("SPEED_DIAL_TIMEOUT_MS", str(judge.get("timeout_ms", 2500)))
    )
    temperature = float(
        os.getenv("SPEED_DIAL_TEMPERATURE", str(judge.get("temperature", 0.7)))
    )
    max_tokens = int(
        os.getenv("SPEED_DIAL_MAX_TOKENS", str(judge.get("max_tokens", 200)))
    )
    uncertain = (
        os.getenv("SPEED_DIAL_UNCERTAIN_MODE", str(judge.get("uncertain_mode", "deny")))
        .strip()
        .lower()
    )
    if uncertain not in {"deny", "ask"}:
        uncertain = "deny"

    prefilter_env = os.getenv("SPEED_DIAL_PREFILTER")
    if prefilter_env is None:
        prefilter_enabled = bool(judge.get("prefilter_enabled", True))
    else:
        prefilter_enabled = prefilter_env.strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }

    force_llm_env = os.getenv("SPEED_DIAL_FORCE_LLM")
    if force_llm_env is None:
        force_llm = bool(judge.get("force_llm", False))
    else:
        force_llm = force_llm_env.strip().lower() in {"1", "true", "yes", "on"}

    # Experimental opt-ins: require an explicit affirmative value; default OFF.
    def _opt_in(env_name: str, toml_key: str) -> bool:
        raw = os.getenv(env_name)
        if raw is not None:
            return raw.strip().lower() in {"1", "true", "yes", "on"}
        value = judge.get(toml_key, False)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return False  # malformed TOML type (int/list/dict) -> OFF

    adaptive_ensemble = _opt_in("SPEED_DIAL_ADAPTIVE", "adaptive_ensemble")
    context_enabled = _opt_in("SPEED_DIAL_CONTEXT", "context_enabled")
    context_root_raw = os.getenv("SPEED_DIAL_CONTEXT_ROOT", str(judge.get("context_root") or ""))
    context_root = context_root_raw.strip() or None

    return Settings(
        tier=_normalize_tier(str(tier_raw)),
        samples=_clamp_samples(samples),
        agreement_threshold=agreement,
        timeout_ms=timeout_ms,
        temperature=temperature,
        max_tokens=max_tokens,
        model_ultrafast=os.getenv(
            "SPEED_DIAL_MODEL_ULTRAFAST",
            str(
                models.get(
                    "ultrafast",
                    "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast",
                )
            ),
        ),
        model_standard=os.getenv(
            "SPEED_DIAL_MODEL_STANDARD",
            str(
                models.get(
                    "standard",
                    "accounts/fireworks/models/deepseek-v4p1-flash-1017",
                )
            ),
        ),
        api_base_url=os.getenv(
            "FIREWORKS_API_BASE",
            str(api.get("base_url", "https://api.fireworks.ai/inference/v1")),
        ),
        latency_log=os.getenv(
            "SPEED_DIAL_LATENCY_LOG",
            str(logging.get("latency_log", "./logs/latency.jsonl")),
        ),
        prefilter_enabled=prefilter_enabled,
        force_llm=force_llm,
        uncertain_mode=uncertain,  # type: ignore[arg-type]
        adaptive_ensemble=adaptive_ensemble,
        context_enabled=context_enabled,
        context_root=context_root,
    )
