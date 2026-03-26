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

        # Fixed complete label set, all resource types use the same label set,
        # empty labels are left as empty strings
        # Label order matches your expected output:
        # endpoint, id, name, paths, plugin_scope, route_id, route_name,
        # service_id, service_name, tags, target, upstream_id, upstream_name,
        # weight, workspace
        label_names = [
            "endpoint", "id", "name",
            "paths",
            "plugin_scope", "route_id", "route_name",
            "service_id", "service_name",
            "tags",
            "target", "upstream_id", "upstream_name",
            "weight",
            "workspace",
        ]

        info_metric = GaugeMetricFamily(
            "kong_resource_info",
            "Discovered Kong resources",
            labels=label_names,
        )

        for endpoint, resources in sorted(snapshot.resources_by_endpoint.items()):
            for resource in resources:
                # Use dictionary to ensure correct label order
                labels = {
                    "endpoint": endpoint,
                    "id": str(resource.get("id", "unknown")),
                    "name": _resource_name(resource),
                    "paths": "",
                    "plugin_scope": "",
                    "route_id": "",
                    "route_name": "",
                    "service_id": "",
                    "service_name": "",
                    "tags": (
                        ",".join(sorted(resource["tags"]))
                        if isinstance(resource.get("tags"), list)
                        else ""
                    ),
                    "target": "",
                    "upstream_id": "",
                    "upstream_name": "",
                    "weight": "",
                    "workspace": workspace,
                }

                # Fill type-specific fields
                if endpoint == "targets":
                    labels["target"] = resource.get("target", "")
                    labels["weight"] = str(resource.get("weight", 0))
                    labels["upstream_id"] = resource.get("_upstream_id", "")
                    labels["upstream_name"] = resource.get("_upstream_name", "")

                if endpoint == "plugins":
                    labels["plugin_scope"] = resource.get("_plugin_scope", "global")
                    labels["service_id"] = str(resource.get("_service_id", ""))
                    labels["service_name"] = resource.get("_service_name", "")
                    labels["route_id"] = str(resource.get("_route_id", ""))
                    labels["route_name"] = resource.get("_route_name", "")

                if endpoint == "routes":
                    labels["service_id"] = resource.get("_service_id", "")
                    labels["service_name"] = resource.get("_service_name", "")
                    paths = resource.get("paths", [])
                    labels["paths"] = "|".join(paths) if isinstance(paths, list) else ""

                if endpoint == "services":
                    # Service also has path field, export it
                    # Kong may return path directly or parsed from URL
                    path = resource.get("path")
                    if path is None:
                        path = ""
                    elif not isinstance(path, str):
                        path = str(path)
                    labels["paths"] = path

                # Output in definition order to guarantee correctness
                final_labels = [labels[name] for name in label_names]
                info_metric.add_metric(final_labels, 1)
        yield info_metric
