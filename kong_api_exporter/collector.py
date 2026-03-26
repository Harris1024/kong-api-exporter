from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, Metric

from .config import AppConfig
from .snapshot import SnapshotService


def _resource_name(resource: dict[str, Any]) -> str:
    for key in ("name", "username", "host", "path", "id"):
        value = resource.get(key)
        if isinstance(value, str) and value:
            return value
    return "unknown"


def _sanitize_error(value: str | None) -> str:
    if value is None:
        return ""
    compact = " ".join(value.split())
    return compact[:200]


class KongResourceCollector:
    def __init__(self, config: AppConfig, snapshot_service: SnapshotService) -> None:
        self._config = config
        self._snapshot_service = snapshot_service

    def collect(self) -> Iterator[Metric]:
        snapshot = self._snapshot_service.get_snapshot()
        up = GaugeMetricFamily("kong_exporter_up", "Whether exporter can fetch Kong resources")
        scrape_duration = GaugeMetricFamily(
            "kong_exporter_last_scrape_duration_seconds",
            "Last successful or failed full scrape duration in seconds",
        )
        snapshot_age = GaugeMetricFamily(
            "kong_exporter_snapshot_age_seconds",
            "Age in seconds of last captured snapshot",
        )
        count_metric = GaugeMetricFamily(
            "kong_resource_count",
            "Number of resources discovered in Kong Admin API endpoint",
            labels=["endpoint", "workspace"],
        )
        endpoint_duration = GaugeMetricFamily(
            "kong_endpoint_scrape_duration_seconds",
            "Scrape duration for each Kong endpoint",
            labels=["endpoint", "workspace"],
        )
        endpoint_up = GaugeMetricFamily(
            "kong_endpoint_up",
            "Endpoint level availability for Kong Admin API resource endpoint",
            labels=["endpoint", "workspace"],
        )
        endpoint_last_error = GaugeMetricFamily(
            "kong_endpoint_last_error",
            "Unix timestamp of last endpoint error, 0 when no error",
            labels=(
                ["endpoint", "workspace", "error"]
                if self._config.endpoint_error_include_message
                else ["endpoint", "workspace"]
            ),
        )
        endpoint_error_total = CounterMetricFamily(
            "kong_endpoint_error_total",
            "Total number of endpoint scrape failures",
            labels=["endpoint", "workspace"],
        )

        workspace = self._config.kong_workspace or "default"
        if snapshot is None:
            up.add_metric([], 0)
            scrape_duration.add_metric([], 0)
            snapshot_age.add_metric([], 0)
            yield up
            yield scrape_duration
            yield snapshot_age
            yield count_metric
            yield endpoint_duration
            yield endpoint_up
            yield endpoint_last_error
            yield endpoint_error_total
            return

        snapshot_seconds = (datetime.now(timezone.utc) - snapshot.captured_at).total_seconds()
        up.add_metric([], 1 if snapshot.success else 0)
        scrape_duration.add_metric([], snapshot.scrape_duration_seconds)
        snapshot_age.add_metric([], max(snapshot_seconds, 0))

        for endpoint, resources in sorted(snapshot.resources_by_endpoint.items()):
            count_metric.add_metric([endpoint, workspace], len(resources))
        for endpoint, duration in sorted(snapshot.endpoint_durations.items()):
            endpoint_duration.add_metric([endpoint, workspace], duration)
        for endpoint, state in sorted(snapshot.endpoint_states.items()):
            endpoint_up.add_metric([endpoint, workspace], 1 if state.up else 0)
            timestamp = state.last_error_at.timestamp() if state.last_error_at else 0
            if self._config.endpoint_error_include_message:
                endpoint_last_error.add_metric(
                    [endpoint, workspace, _sanitize_error(state.last_error_message)],
                    timestamp,
                )
            else:
                endpoint_last_error.add_metric([endpoint, workspace], timestamp)
            endpoint_error_total.add_metric([endpoint, workspace], state.error_total)

        yield up
        yield scrape_duration
        yield snapshot_age
        yield count_metric
        yield endpoint_duration
        yield endpoint_up
        yield endpoint_last_error
        yield endpoint_error_total

        if not self._config.enable_resource_info:
            return

        info_labels = ["endpoint", "id", "workspace"]
        if self._config.resource_info_include_name:
            info_labels.append("name")
        if self._config.resource_info_include_tags:
            info_labels.append("tags")
        info_metric = GaugeMetricFamily(
            "kong_resource_info",
            "Discovered Kong resources",
            labels=info_labels,
        )
        for endpoint, resources in sorted(snapshot.resources_by_endpoint.items()):
            for resource in resources:
                resource_id = str(resource.get("id", "unknown"))
                labels = [endpoint, resource_id, workspace]
                if self._config.resource_info_include_name:
                    labels.append(_resource_name(resource))
                if self._config.resource_info_include_tags:
                    tags = resource.get("tags")
                    tags_value = ",".join(sorted(tags)) if isinstance(tags, list) else ""
                    labels.append(tags_value)
                info_metric.add_metric(labels, 1)
        yield info_metric
