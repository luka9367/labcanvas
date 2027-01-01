"""Closed/open/half-open circuit breaker shared by gateway providers."""

from __future__ import annotations

import time
from typing import Any, Optional


class GatewayCircuitOpen(RuntimeError):
    """Raised when the provider circuit breaker is open."""


class CircuitBreaker:
    """Minimal closed/open/half-open breaker for outbound provider calls."""

    def __init__(self, failure_threshold: int = 4, cooldown_seconds: float = 30.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.failures = 0
        self.opened_at: Optional[float] = None
        self.last_error: Optional[str] = None

    def allow(self) -> None:
        if self.opened_at is None:
            return
        elapsed = time.monotonic() - self.opened_at
        if elapsed < self.cooldown_seconds:
            remaining = max(1, int(self.cooldown_seconds - elapsed))
            raise GatewayCircuitOpen(f"模型服务暂时熔断，{remaining} 秒后自动恢复重试")
        # Half-open: allow one probe request.
        self.opened_at = None
        self.failures = 0

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None
        self.last_error = None

    def record_failure(self, error: str) -> None:
        self.failures += 1
        self.last_error = error[:200]
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()

    def status(self) -> dict[str, Any]:
        if self.opened_at is not None:
            remaining = max(0, int(self.cooldown_seconds - (time.monotonic() - self.opened_at)))
            state = "open" if remaining > 0 else "half-open"
        else:
            remaining = 0
            state = "closed" if self.failures == 0 else "degraded"
        return {
            "state": state,
            "consecutive_failures": self.failures,
            "cooldown_remaining_s": remaining,
            "threshold": self.failure_threshold,
            "last_error": self.last_error,
        }
