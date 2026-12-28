"""Resilience primitives for dedicated agent-runtime workers."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

LOGGER = logging.getLogger("agent_runtime.main")


class CircuitBreaker:
    """Single-probe half-open circuit breaker for orchestrator connectivity.

    States:
        CLOSED  — normal operation
        OPEN    — orchestrator unreachable; reject requests immediately
        HALF    — single probe in flight; concurrent callers fail fast until probe resolves
    """

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF = "HALF"

    FAILURE_THRESHOLD = int(os.getenv("CIRCUIT_FAILURE_THRESHOLD", "5"))
    RECOVERY_SECONDS = float(os.getenv("CIRCUIT_RECOVERY_SECONDS", "30.0"))
    HALF_OPEN_PROBE_TIMEOUT_SECONDS = float(
        os.getenv("CIRCUIT_HALF_OPEN_PROBE_TIMEOUT_SECONDS", "60.0")
    )

    def __init__(self, *, worker_agent_id_fn: Any = None, circuit_counter: Any = None) -> None:
        self.state = self.CLOSED
        self._failures = 0
        self._opened_at: float = 0.0
        self._half_open_in_flight: bool = False
        self._half_open_deadline: float = 0.0
        self._worker_agent_id_fn = worker_agent_id_fn
        self._circuit_counter = circuit_counter

    def record_success(self) -> None:
        self._failures = 0
        self._half_open_in_flight = False
        self._half_open_deadline = 0.0
        self.state = self.CLOSED

    def record_failure(self) -> None:
        was_half_open = self.state == self.HALF
        self._half_open_in_flight = False
        self._half_open_deadline = 0.0
        self._failures += 1
        if was_half_open or self._failures >= self.FAILURE_THRESHOLD:
            if self.state != self.OPEN:
                agent_id = (
                    self._worker_agent_id_fn()
                    if callable(self._worker_agent_id_fn)
                    else "<unknown>"
                )
                LOGGER.warning(
                    "circuit breaker OPEN after %d consecutive failures for agent %s",
                    self._failures,
                    agent_id or "<unknown>",
                )
                if self._circuit_counter is not None:
                    self._circuit_counter.labels(agent_id=agent_id or "unknown").inc()
            self.state = self.OPEN
            self._opened_at = time.time()

    def release_half_open_probe(self) -> None:
        """Release an unfinished half-open probe slot (e.g. on cancellation)."""
        if self.state == self.HALF and self._half_open_in_flight:
            self._half_open_in_flight = False
            self._half_open_deadline = 0.0
            self.state = self.OPEN
            self._opened_at = time.time()

    def is_open(self) -> bool:
        now = time.time()
        if self.state == self.OPEN:
            if now - self._opened_at >= self.RECOVERY_SECONDS:
                LOGGER.info("circuit breaker entering HALF-OPEN for single probe")
                self.state = self.HALF
                self._half_open_in_flight = True
                self._half_open_deadline = now + self.HALF_OPEN_PROBE_TIMEOUT_SECONDS
                return False
            return True
        if self.state == self.HALF:
            if self._half_open_in_flight and now < self._half_open_deadline:
                return True
            self._half_open_in_flight = True
            self._half_open_deadline = now + self.HALF_OPEN_PROBE_TIMEOUT_SECONDS
            return False
        return False
