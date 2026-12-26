"""Authenticated load and soak test harness for theFactory API Gateway.

Usage:
    LOCUST_API_KEY=<key> locust -f tests/load/locustfile.py --host http://127.0.0.1:8100
"""

from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task

_SUBMIT_ENABLED = os.getenv("LOCUST_ENABLE_MISSION_SUBMIT", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}


class MissionLoadUser(HttpUser):
    """Simulates authenticated Mission Control and operator API traffic."""

    wait_time = between(1, 2)

    def _auth_headers(self, *, idempotency_key: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        api_key = os.getenv("LOCUST_API_KEY", "").strip()
        if api_key:
            headers["X-API-Key"] = api_key
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    @task(5)
    def check_health(self) -> None:
        self.client.get("/health", name="/health")

    @task(4)
    def list_missions(self) -> None:
        self.client.get(
            "/v1/missions?limit=20",
            headers=self._auth_headers(),
            name="/v1/missions?limit=20",
        )

    @task(3)
    def get_operations_summary(self) -> None:
        self.client.get(
            "/v1/operations/summary",
            headers=self._auth_headers(),
            name="/v1/operations/summary",
        )

    @task(1)
    def submit_and_check_mission(self) -> None:
        if not _SUBMIT_ENABLED:
            return
        idem_key = f"locust-{uuid.uuid4()}"
        create = self.client.post(
            "/v1/missions",
            headers=self._auth_headers(idempotency_key=idem_key),
            json={
                "prompt": "Load test mission for orchestration throughput",
                "requested_target_language": "python",
                "metadata": {"source": "locust", "idempotency_key": idem_key},
            },
            name="/v1/missions [POST]",
        )
        if create.status_code >= 400:
            return
        mission_id = create.json().get("mission_id")
        if not mission_id:
            return
        headers = self._auth_headers()
        self.client.get(
            f"/v1/missions/{mission_id}",
            headers=headers,
            name="/v1/missions/{mission_id}",
        )
        self.client.get(
            f"/v1/missions/{mission_id}/events?limit=10",
            headers=headers,
            name="/v1/missions/{mission_id}/events",
        )
