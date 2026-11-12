"""Quota Governor and Token Bucket Rate Limiter.

Controls RPM (Requests Per Minute), TPM (Tokens Per Minute), and RPD (Requests Per Day)
per (provider, model). Includes circuit breaker state and supports injected test clocks.

Never hard-codes Gemini rate limits. If limits are unconfigured, cloud calls are disabled.
"""

import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

logger = logging.getLogger("nexora.quota_governor")


@dataclass
class ModelLimits:
    rpm: int = 0
    tpm: int = 0
    rpd: int = 0


@dataclass
class BucketState:
    tokens_rpm: float = 0.0
    tokens_tpm: float = 0.0
    daily_requests: int = 0
    last_update: float = 0.0
    last_day: str = ""
    consecutive_failures: int = 0
    circuit_state: str = "closed"  # closed, open, half_open
    circuit_opened_at: float = 0.0


class QuotaGovernor:
    """Governor enforcing RPM, TPM, RPD and circuit breaker state per model."""

    def __init__(
        self,
        limits_file: Optional[Path] = None,
        clock: Any = time.time,
        circuit_cooldown_sec: float = 60.0,
        max_consecutive_failures: int = 5,
    ):
        self.clock = clock
        self.circuit_cooldown_sec = circuit_cooldown_sec
        self.max_consecutive_failures = max_consecutive_failures
        self._states: Dict[Tuple[str, str], BucketState] = {}
        self.limits: Dict[Tuple[str, str], ModelLimits] = {}
        self._load_limits(limits_file)

    def _load_limits(self, limits_file: Optional[Path]):
        cfg_path = limits_file or os.getenv("NEXORA_GEMINI_LIMITS")
        if cfg_path and Path(cfg_path).is_file():
            try:
                data = yaml.safe_load(Path(cfg_path).read_text(encoding="utf-8")) or {}
                for prov, models in data.items():
                    for model_name, lims in models.items():
                        key = (prov.lower(), model_name.lower())
                        self.limits[key] = ModelLimits(
                            rpm=int(lims.get("rpm", 0)),
                            tpm=int(lims.get("tpm", 0)),
                            rpd=int(lims.get("rpd", 0)),
                        )
            except Exception as e:
                logger.warning(f"Failed to load quota limits file: {e}")

    def set_limits(self, provider: str, model: str, rpm: int, tpm: int, rpd: int):
        self.limits[(provider.lower(), model.lower())] = ModelLimits(rpm=rpm, tpm=tpm, rpd=rpd)

    def _get_state(self, key: Tuple[str, str], now: float) -> BucketState:
        if key not in self._states:
            limits = self.limits.get(key, ModelLimits())
            self._states[key] = BucketState(
                tokens_rpm=float(limits.rpm),
                tokens_tpm=float(limits.tpm),
                last_update=now,
                last_day=datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d"),
            )
        state = self._states[key]
        limits = self.limits.get(key, ModelLimits())

        # Replenish token bucket based on elapsed time
        elapsed = now - state.last_update
        if elapsed > 0:
            if limits.rpm > 0:
                refill_rpm = (limits.rpm / 60.0) * elapsed
                state.tokens_rpm = min(float(limits.rpm), state.tokens_rpm + refill_rpm)
            if limits.tpm > 0:
                refill_tpm = (limits.tpm / 60.0) * elapsed
                state.tokens_tpm = min(float(limits.tpm), state.tokens_tpm + refill_tpm)
            state.last_update = now

        # Daily request reset
        current_day = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")
        if current_day != state.last_day:
            state.daily_requests = 0
            state.last_day = current_day

        # Circuit breaker cooldown check
        if state.circuit_state == "open":
            if now - state.circuit_opened_at >= self.circuit_cooldown_sec:
                state.circuit_state = "half_open"

        return state

    def check_permit(self, provider: str, model: str, est_tokens: int = 100) -> Tuple[bool, str]:
        prov = provider.lower()
        mdl = model.lower()
        key = (prov, mdl)

        # Cloud calls disabled by default if limits not configured
        if prov == "gemini" and key not in self.limits:
            return False, "cloud_disabled_no_limits_configured"

        now = self.clock()
        state = self._get_state(key, now)
        limits = self.limits.get(key)

        if state.circuit_state == "open":
            return False, "circuit_breaker_open"

        if limits:
            if limits.rpd == 0 or (limits.rpd > 0 and state.daily_requests >= limits.rpd):
                return False, "daily_request_cap_exhausted"
            if limits.rpm == 0 or (limits.rpm > 0 and state.tokens_rpm < 1.0):
                return False, "rpm_exhausted"
            if limits.tpm == 0 or (limits.tpm > 0 and state.tokens_tpm < est_tokens):
                return False, "tpm_exhausted"

        return True, "permitted"

    def consume(self, provider: str, model: str, est_tokens: int = 100):
        key = (provider.lower(), model.lower())
        now = self.clock()
        state = self._get_state(key, now)
        limits = self.limits.get(key)

        if limits:
            state.tokens_rpm = max(0.0, state.tokens_rpm - 1.0)
            state.tokens_tpm = max(0.0, state.tokens_tpm - est_tokens)
            state.daily_requests += 1

    def record_outcome(self, provider: str, model: str, success: bool):
        key = (provider.lower(), model.lower())
        now = self.clock()
        state = self._get_state(key, now)

        if success:
            state.consecutive_failures = 0
            if state.circuit_state == "half_open":
                state.circuit_state = "closed"
        else:
            state.consecutive_failures += 1
            if state.consecutive_failures >= self.max_consecutive_failures:
                state.circuit_state = "open"
                state.circuit_opened_at = now
