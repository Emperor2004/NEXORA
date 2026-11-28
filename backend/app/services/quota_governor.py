"""Quota Governor and Token Bucket Rate Limiter.

Controls RPM (Requests Per Minute), TPM (Tokens Per Minute), and RPD (Requests Per Day)
per (provider, model). Includes circuit breaker state and supports injected test clocks.

Never hard-codes Gemini rate limits. If limits are unconfigured, cloud calls are disabled.
"""

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

from app.services.opportunity_store import LocalOpportunityStore

logger = logging.getLogger("nexora.quota_governor")

try:
    import zoneinfo
    PACIFIC_TZ = zoneinfo.ZoneInfo("America/Los_Angeles")
except Exception:
    PACIFIC_TZ = timezone(timedelta(hours=-8))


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
    cooldown_until: float = 0.0


_PROCESS_GOVERNOR: Optional["QuotaGovernor"] = None


def get_process_governor(store: Optional[LocalOpportunityStore] = None) -> "QuotaGovernor":
    global _PROCESS_GOVERNOR
    if _PROCESS_GOVERNOR is None:
        _PROCESS_GOVERNOR = QuotaGovernor(store=store)
    return _PROCESS_GOVERNOR


def set_process_governor(gov: "QuotaGovernor") -> None:
    global _PROCESS_GOVERNOR
    _PROCESS_GOVERNOR = gov


class QuotaGovernor:
    """Governor enforcing RPM, TPM, RPD and circuit breaker state per model."""

    def __init__(
        self,
        limits_file: Optional[Path] = None,
        clock: Any = time.time,
        circuit_cooldown_sec: float = 60.0,
        max_consecutive_failures: int = 5,
        store: Optional[LocalOpportunityStore] = None,
    ):
        self.clock = clock
        self.circuit_cooldown_sec = circuit_cooldown_sec
        self.max_consecutive_failures = max_consecutive_failures
        self._states: Dict[Tuple[str, str], BucketState] = {}
        self.limits: Dict[Tuple[str, str], ModelLimits] = {}
        self._lock = threading.Lock()
        self._load_limits(limits_file)
        if store:
            self._load_ledger_daily_usage(store, self.clock())

    def _load_ledger_daily_usage(self, store: LocalOpportunityStore, now: float):
        pacific_today = datetime.fromtimestamp(now, tz=PACIFIC_TZ).strftime("%Y-%m-%d")
        try:
            with store._connect() as conn:
                rows = conn.execute("SELECT provider, model, ts FROM llm_usage_ledger").fetchall()
                for r in rows:
                    ts_str = r["ts"]
                    try:
                        dt = datetime.fromisoformat(ts_str)
                        pac_dt = dt.astimezone(PACIFIC_TZ)
                        if pac_dt.strftime("%Y-%m-%d") == pacific_today:
                            key = (r["provider"].lower(), r["model"].lower())
                            state = self._get_state(key, now)
                            state.daily_requests += 1
                    except Exception:
                        pass
        except Exception as exc:
            logger.debug(f"Could not load ledger usage: {exc}")

    def _load_limits(self, limits_file: Optional[Path]):
        default_file = Path(__file__).resolve().parents[3] / "models" / "registry" / "gemini_limits.yaml"
        cfg_path = limits_file or os.getenv("NEXORA_GEMINI_LIMITS") or (default_file if default_file.is_file() else None)
        if cfg_path and Path(cfg_path).is_file():
            try:
                data = yaml.safe_load(Path(cfg_path).read_text(encoding="utf-8")) or {}
                for prov, models in data.items():
                    if not isinstance(models, dict):
                        continue
                    for model_name, lims in models.items():
                        if not isinstance(lims, dict):
                            continue
                        key = (prov.lower(), model_name.lower())
                        rpm_raw = lims.get("rpm")
                        tpm_raw = lims.get("tpm")
                        rpd_raw = lims.get("rpd")
                        if rpm_raw is None or tpm_raw is None or rpd_raw is None:
                            self.limits[key] = ModelLimits(rpm=0, tpm=0, rpd=0)
                        else:
                            try:
                                self.limits[key] = ModelLimits(
                                    rpm=int(rpm_raw),
                                    tpm=int(tpm_raw),
                                    rpd=int(rpd_raw),
                                )
                            except (ValueError, TypeError):
                                self.limits[key] = ModelLimits(rpm=0, tpm=0, rpd=0)
            except Exception as e:
                logger.warning(f"Failed to load quota limits file: {e}")

    def set_limits(self, provider: str, model: str, rpm: int, tpm: int, rpd: int):
        with self._lock:
            key = (provider.lower(), model.lower())
            self.limits[key] = ModelLimits(rpm=rpm, tpm=tpm, rpd=rpd)
            if key in self._states:
                state = self._states[key]
                state.tokens_rpm = float(rpm)
                state.tokens_tpm = float(tpm)

    def _get_state(self, key: Tuple[str, str], now: float) -> BucketState:
        if key not in self._states:
            limits = self.limits.get(key, ModelLimits())
            self._states[key] = BucketState(
                tokens_rpm=float(limits.rpm),
                tokens_tpm=float(limits.tpm),
                last_update=now,
                last_day=datetime.fromtimestamp(now, tz=PACIFIC_TZ).strftime("%Y-%m-%d"),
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

        # Daily request reset at Pacific midnight
        current_day = datetime.fromtimestamp(now, tz=PACIFIC_TZ).strftime("%Y-%m-%d")
        if current_day != state.last_day:
            state.daily_requests = 0
            state.last_day = current_day

        # Circuit breaker cooldown check
        if state.circuit_state == "open":
            if now - state.circuit_opened_at >= self.circuit_cooldown_sec:
                state.circuit_state = "half_open"

        return state

    def record_retry_after(self, provider: str, model: str, retry_after_seconds: float):
        with self._lock:
            key = (provider.lower(), model.lower())
            now = self.clock()
            state = self._get_state(key, now)
            state.cooldown_until = now + retry_after_seconds

    def check_permit(self, provider: str, model: str, est_tokens: int = 100) -> Tuple[bool, str]:
        prov = provider.lower()
        mdl = model.lower()
        key = (prov, mdl)

        with self._lock:
            return self._check_permit_unlocked(prov, mdl, est_tokens)

    def _check_permit_unlocked(self, provider: str, model: str, est_tokens: int) -> Tuple[bool, str]:
        key = (provider, model)
        if provider == "gemini" and key not in self.limits:
            return False, "cloud_disabled_no_limits_configured"

        now = self.clock()
        state = self._get_state(key, now)
        limits = self.limits.get(key)
        if now < state.cooldown_until:
            return False, "retry_after_cooldown"
        if state.circuit_state == "open":
            return False, "circuit_breaker_open"
        if limits:
            if limits.rpm <= 0 or limits.tpm <= 0 or limits.rpd <= 0:
                return False, "incomplete_limits"
            if state.daily_requests >= limits.rpd:
                return False, "daily_request_cap_exhausted"
            if state.tokens_rpm < 1.0:
                return False, "rpm_exhausted"
            if state.tokens_tpm < est_tokens:
                return False, "tpm_exhausted"
        return True, "permitted"

    def acquire_permit(self, provider: str, model: str, est_tokens: int = 100) -> Tuple[bool, str]:
        """Atomically check and reserve quota so concurrent callers cannot over-admit."""
        prov, mdl = provider.lower(), model.lower()
        with self._lock:
            permitted, reason = self._check_permit_unlocked(prov, mdl, est_tokens)
            if not permitted:
                return False, reason
            key = (prov, mdl)
            limits = self.limits.get(key)
            if limits:
                state = self._get_state(key, self.clock())
                state.tokens_rpm = max(0.0, state.tokens_rpm - 1.0)
                state.tokens_tpm = max(0.0, state.tokens_tpm - est_tokens)
                state.daily_requests += 1
            return True, "permitted"

    def consume(self, provider: str, model: str, est_tokens: int = 100):
        with self._lock:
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
        with self._lock:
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
