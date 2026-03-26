from __future__ import annotations

from datetime import datetime, timezone

from kong_api_exporter.collector import KongResourceCollector
from kong_api_exporter.config import AppConfig
from kong_api_exporter.snapshot import EndpointState, Snapshot


class DummySnapshotService:
    def __init__(self, snapshot: Snapshot | None) -> None:
        self._snapshot = snapshot

    def get_snapshot(self) -> Snapshot | None:
        return self._snapshot


def _config(enable_resource_info: bool = True) -> AppConfig:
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
        enable_resource_info=enable_resource_info,
        resource_info_include_name=False,
        resource_info_include_tags=False,
        resource_endpoints=["services"],
    )


def test_collector_emits_count_and_info_metrics() -> None:
    snapshot = Snapshot(
        captured_at=datetime.now(timezone.utc),
        resources_by_endpoint={
            "services": [
                {"id": "svc-1", "name": "orders", "tags": ["prod"]},
                {"id": "svc-2", "name": "users"},
            ]
        },
        endpoint_durations={"services": 0.32},
        endpoint_states={
            "services": EndpointState(
                endpoint="services",
                up=True,
                error_total=0,
                last_error_message=None,
                last_error_at=None,
                last_success_at=datetime.now(timezone.utc),
                last_duration_seconds=0.32,
            )
        },
        scrape_duration_seconds=0.7,
        success=True,
        error=None,
    )
    collector = KongResourceCollector(_config(True), DummySnapshotService(snapshot))

    names = [metric.name for metric in collector.collect()]

    assert "kong_exporter_up" in names
    assert "kong_resource_count" in names
    assert "kong_resource_info" in names
    assert "kong_endpoint_up" in names
    assert "kong_endpoint_last_error" in names
    assert "kong_endpoint_error_total" in names or "kong_endpoint_error" in names


def test_collector_can_disable_resource_info() -> None:
    snapshot = Snapshot(
        captured_at=datetime.now(timezone.utc),
        resources_by_endpoint={"services": [{"id": "svc-1", "name": "orders"}]},
        endpoint_durations={"services": 0.2},
        endpoint_states={
            "services": EndpointState(
                endpoint="services",
                up=True,
                error_total=0,
                last_error_message=None,
                last_error_at=None,
                last_success_at=datetime.now(timezone.utc),
                last_duration_seconds=0.2,
            )
        },
        scrape_duration_seconds=0.4,
        success=True,
        error=None,
    )
    collector = KongResourceCollector(_config(False), DummySnapshotService(snapshot))

    names = [metric.name for metric in collector.collect()]

    assert "kong_resource_info" not in names
