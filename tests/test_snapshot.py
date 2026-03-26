from __future__ import annotations

import json
from datetime import datetime, timezone

from kong_api_exporter.config import AppConfig
from kong_api_exporter.kong_client import FetchResult
from kong_api_exporter.snapshot import (
    SnapshotService,
    _format_error_summary,
    _format_failure_log,
)


class SequencedClient:
    def __init__(self, responses: dict[str, list[FetchResult | Exception]]) -> None:
        self._responses = responses
        self._calls: dict[str, int] = {}

    def fetch_all(self, endpoint: str) -> FetchResult:
        index = self._calls.get(endpoint, 0)
        self._calls[endpoint] = index + 1
        current = self._responses[endpoint][index]
        if isinstance(current, Exception):
            raise current
        return current


def _config() -> AppConfig:
    return AppConfig(
        kong_admin_url="http://kong-admin:8001",
        kong_admin_token=None,
        kong_admin_token_file=None,
        kong_workspace="default",
        kong_verify_tls=True,
        kong_ca_cert=None,
        kong_client_cert=None,
        kong_client_key=None,
        kong_timeout_seconds=10.0,
        kong_connect_timeout_seconds=1.0,
        kong_read_timeout_seconds=2.0,
        poll_interval_seconds=30.0,
        max_retries=1,
        backoff_factor=0.1,
        max_workers=2,
        qps_limit=0,
        request_jitter_seconds=0,
        listen_host="0.0.0.0",
        listen_port=9800,
        log_level="INFO",
        ready_stale_factor=3,
        enable_debug_snapshot_endpoint=False,
        enable_resource_info=True,
        resource_info_include_name=False,
        resource_info_include_tags=False,
        resource_endpoints=["services", "routes"],
    )


def _result(endpoint: str, resource_id: str) -> FetchResult:
    return FetchResult(
        endpoint=endpoint,
        resources=[{"id": resource_id, "name": f"{endpoint}-{resource_id}"}],
        duration_seconds=0.1,
    )


def test_snapshot_keeps_previous_data_when_one_endpoint_fails() -> None:
    client = SequencedClient(
        {
            "services": [_result("services", "svc-1"), _result("services", "svc-2")],
            "routes": [_result("routes", "route-1"), RuntimeError("routes timeout")],
        }
    )
    service = SnapshotService(_config(), client)  # type: ignore[arg-type]

    service.refresh()
    first = service.get_snapshot()
    assert first is not None
    assert first.success is True
    assert first.endpoint_states["routes"].up is True
    assert first.resources_by_endpoint["routes"][0]["id"] == "route-1"

    service.refresh()
    second = service.get_snapshot()
    assert second is not None
    assert second.success is True
    assert second.endpoint_states["services"].up is True
    assert second.endpoint_states["routes"].up is False
    assert second.endpoint_states["routes"].error_total == 1
    assert second.resources_by_endpoint["routes"][0]["id"] == "route-1"
    assert "routes timeout" in (second.error or "")


def test_snapshot_is_failed_when_all_endpoints_fail_initially() -> None:
    client = SequencedClient(
        {
            "services": [RuntimeError("services down")],
            "routes": [RuntimeError("routes down")],
        }
    )
    service = SnapshotService(_config(), client)  # type: ignore[arg-type]

    service.refresh()
    snapshot = service.get_snapshot()

    assert snapshot is not None
    assert snapshot.success is False
    assert snapshot.endpoint_states["services"].error_total == 1
    assert snapshot.endpoint_states["routes"].error_total == 1


def test_snapshot_failure_log_is_structured_json() -> None:
    captured_at = datetime.now(timezone.utc)
    exc = RuntimeError("upstream timeout")

    raw_log = _format_failure_log(
        endpoint="routes",
        exc=exc,
        captured_at=captured_at,
        previous_error_total=2,
    )
    payload = json.loads(raw_log)

    assert payload["event"] == "kong_endpoint_scrape_failure"
    assert payload["endpoint"] == "routes"
    assert payload["error_type"] == "RuntimeError"
    assert payload["error_message"] == "upstream timeout"
    assert payload["error_total"] == 3
    assert payload["captured_at"] == captured_at.isoformat()
    assert "RuntimeError: upstream timeout" in payload["traceback"]
    assert _format_error_summary("routes", exc) == "routes: RuntimeError: upstream timeout"
