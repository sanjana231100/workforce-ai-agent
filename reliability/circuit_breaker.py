"""Circuit breaker for the external web-search tool."""

from __future__ import annotations

import time
from typing import Callable


class CircuitBreaker:
    """Opens after consecutive failures and recovers after a cooldown."""

    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        recovery_timeout: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._clock = clock or time.monotonic
        self.failure_count = 0
        self.state = "closed"
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.state == "open":
            assert self.opened_at is not None
            if self._clock() - self.opened_at >= self.recovery_timeout:
                self.state = "half_open"
                return True
            return False
        return True

    def record_success(self) -> None:
        self.failure_count = 0
        self.state = "closed"
        self.opened_at = None

    def record_failure(self) -> None:
        self.failure_count += 1
        if self.state == "half_open" or self.failure_count >= self.failure_threshold:
            self.state = "open"
            self.opened_at = self._clock()

    def reset(self) -> None:
        self.failure_count = 0
        self.state = "closed"
        self.opened_at = None


web_search_breaker = CircuitBreaker("web_search")
