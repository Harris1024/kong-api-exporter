from __future__ import annotations

import json
import logging
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any

from .config import AppConfig
from .kong_client import FetchResult, KongClient

LOGGER = logging.getLogger(__name__)


def _format_error_summary(endpoint: str, exc: Exception) -> str:
    return f"{endpoint}: {exc.__class__.__name__}: {exc}"


def _format_failure_log(
    endpoint: str,
    exc: Exception,
    captured_at: datetime,
    previous_error_total: int,
) -> str:
    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
    payload = {
        "event": "kong_endpoint_scrape_failure",
        "endpoint": endpoint,
        "error_type": exc.__class__.__name__,
        "error_message": str(exc),
        "error_total": previous_error_total + 1,
        "captured_at": captured_at.isoformat(),
        "traceback": trace[:4000],
    }
    return json.dumps(payload, ensure_ascii=False)


@dataclass(frozen=True)
class EndpointState:
    endpoint: str
    up: bool
    error_total: int
    last_error_message: str | None
    last_error_at: datetime | None
    last_success_at: datetime | None
    last_duration_seconds: float


@dataclass(frozen=True)
class Snapshot:
    captured_at: datetime
    resources_by_endpoint: dict[str, list[dict[str, Any]]]
    endpoint_durations: dict[str, float]
    endpoint_states: dict[str, EndpointState]
    scrape_duration_seconds: float
    success: bool
    error: str | None


class SnapshotService:
    def __init__(self, config: AppConfig, client: KongClient) -> None:
        self._config = config
        self._client = client
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot: Snapshot | None = None
        self._last_success_at: datetime | None = None
        self._endpoint_states: dict[str, EndpointState] = {
            endpoint: EndpointState(
                endpoint=endpoint,
                up=False,
                error_total=0,
                last_error_message=None,
                last_error_at=None,
                last_success_at=None,
                last_duration_seconds=0,
            )
            for endpoint in self._config.resource_endpoints
        }

    def start(self) -> None:
        self.refresh()
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name="kong-exporter-poller",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def refresh(self) -> None:
        started = monotonic()
        captured_at = datetime.now(timezone.utc)

        with self._lock:
            previous_snapshot = self._snapshot
            previous_states = dict(self._endpoint_states)

        resources_by_endpoint = (
            dict(previous_snapshot.resources_by_endpoint) if previous_snapshot else {}
        )
        endpoint_durations = dict(previous_snapshot.endpoint_durations) if previous_snapshot else {}

        requested_endpoints = list(dict.fromkeys(self._config.resource_endpoints))
        endpoint_states: dict[str, EndpointState] = {}
        errors: list[str] = []
        success_count = 0
        max_workers = min(max(self._config.max_workers, 1), max(len(requested_endpoints), 1))

        # targets is generated entirely by traversing upstreams,
        # start fresh each time to avoid duplicates
        resources_by_endpoint.pop("targets", None)
        # Ensure it starts empty
        resources_by_endpoint["targets"] = []

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            tasks = {
                executor.submit(self._client.fetch_all, endpoint): endpoint
                for endpoint in requested_endpoints
            }
            for future in as_completed(tasks):
                endpoint = tasks[future]
                previous = previous_states.get(endpoint) or EndpointState(
                    endpoint=endpoint,
                    up=False,
                    error_total=0,
                    last_error_message=None,
                    last_error_at=None,
                    last_success_at=None,
                    last_duration_seconds=0,
                )
                try:
                    result: FetchResult = future.result()
                    resources_by_endpoint[result.endpoint] = result.resources
                    endpoint_durations[result.endpoint] = result.duration_seconds
                    endpoint_states[result.endpoint] = EndpointState(
                        endpoint=result.endpoint,
                        up=True,
                        error_total=previous.error_total,
                        last_error_message=previous.last_error_message,
                        last_error_at=previous.last_error_at,
                        last_success_at=captured_at,
                        last_duration_seconds=result.duration_seconds,
                    )
                    success_count += 1

                    # If processing upstreams and auto-collection enabled,
                    # automatically fetch targets for each upstream
                    if (
                        self._config.resource_info_include_upstream_targets
                        and result.endpoint == "upstreams"
                        and "upstreams" in requested_endpoints
                    ):
                        for upstream in result.resources:
                            upstream_id = upstream.get("id")
                            if upstream_id:
                                try:
                                    targets_result = self._client.fetch_all(
                                        f"upstreams/{upstream_id}/targets"
                                    )
                                    # Add targets as a separate endpoint resource
                                    if targets_result.resources:
                                        existing = resources_by_endpoint.get("targets", [])
                                        for target in targets_result.resources:
                                            # Add upstream metadata for later use
                                            target["_upstream_id"] = upstream_id
                                            target["_upstream_name"] = upstream.get("name")
                                        existing.extend(targets_result.resources)
                                        resources_by_endpoint["targets"] = existing
                                        # Add endpoint state if not exists
                                        if "targets" not in endpoint_states:
                                            endpoint_states["targets"] = EndpointState(
                                                endpoint="targets",
                                                up=True,
                                                error_total=0,
                                                last_error_message=None,
                                                last_error_at=None,
                                                last_success_at=captured_at,
                                                last_duration_seconds=0,
                                            )
                                except Exception as exc:
                                    LOGGER.warning(
                                        f"Failed to fetch targets for upstream {upstream_id}: {exc}"
                                    )

                    # Process plugins, extract association info
                    # for service/route binding
                    if result.endpoint == "plugins" and "plugins" in requested_endpoints:
                        for plugin in result.resources:
                            # Kong API already returns association info,
                            # we just extract and store it
                            # service: { "id": "...", ... } or null
                            # route: { "id": "...", ... } or null
                            # If both are null, it's a global plugin
                            plugin["_plugin_scope"] = "global"
                            if plugin.get("service") is not None:
                                plugin["_service_id"] = plugin["service"].get("id")
                                plugin["_service_name"] = plugin["service"].get("name", "")
                                plugin["_plugin_scope"] = "service"
                            if plugin.get("route") is not None:
                                plugin["_route_id"] = plugin["route"].get("id")
                                plugin["_route_name"] = plugin["route"].get("name", "")
                                plugin["_plugin_scope"] = "route"
                except Exception as exc:
                    errors.append(_format_error_summary(endpoint, exc))
                    LOGGER.error(
                        _format_failure_log(
                            endpoint=endpoint,
                            exc=exc,
                            captured_at=captured_at,
                            previous_error_total=previous.error_total,
                        )
                    )
                    endpoint_states[endpoint] = EndpointState(
                        endpoint=endpoint,
                        up=False,
                        error_total=previous.error_total + 1,
                        last_error_message=_format_error_summary(endpoint, exc),
                        last_error_at=captured_at,
                        last_success_at=previous.last_success_at,
                        last_duration_seconds=previous.last_duration_seconds,
                    )
                    resources_by_endpoint.setdefault(endpoint, [])
                    endpoint_durations.setdefault(endpoint, previous.last_duration_seconds)

        for endpoint in requested_endpoints:
            if endpoint not in endpoint_states:
                previous_state = previous_states.get(endpoint)
                if previous_state is not None:
                    endpoint_states[endpoint] = previous_state
                else:
                    endpoint_states[endpoint] = EndpointState(
                        endpoint=endpoint,
                        up=False,
                        error_total=0,
                        last_error_message="unknown endpoint state",
                        last_error_at=captured_at,
                        last_success_at=None,
                        last_duration_seconds=0,
                    )

        # After all endpoints have been collected, fill association information uniformly
        # 1. Build service_id -> name mapping
        if "services" in resources_by_endpoint:
            service_map: dict[str, str] = {
                service.get("id"): service.get("name", "")
                for service in resources_by_endpoint["services"]
                if service.get("id")
            }
            # Fill service_id/service_name for existing routes
            if "routes" in resources_by_endpoint:
                for route in resources_by_endpoint["routes"]:
                    service_id = route.get("service", {}).get("id")
                    if service_id and service_id in service_map:
                        route["_service_id"] = service_id
                        route["_service_name"] = service_map[service_id]
            # Fill service_name for existing plugins
            if "plugins" in resources_by_endpoint:
                for plugin in resources_by_endpoint["plugins"]:
                    service_id = plugin.get("_service_id")
                    if service_id and service_id in service_map:
                        plugin["_service_name"] = service_map[service_id]
            # Add routes endpoint state if it doesn't exist
            if "routes" not in endpoint_states and "routes" in resources_by_endpoint:
                endpoint_states["routes"] = EndpointState(
                    endpoint="routes",
                    up=True,
                    error_total=0,
                    last_error_message=None,
                    last_error_at=None,
                    last_success_at=captured_at,
                    last_duration_seconds=0,
                )

        # 2. Build route_id -> name mapping, fill route_name for plugins
        if "routes" in resources_by_endpoint:
            route_map: dict[str, str] = {
                route.get("id"): route.get("name", "")
                for route in resources_by_endpoint["routes"]
                if route.get("id")
            }
            if "plugins" in resources_by_endpoint:
                for plugin in resources_by_endpoint["plugins"]:
                    route_id = plugin.get("_route_id")
                    if route_id and route_id in route_map:
                        plugin["_route_name"] = route_map[route_id]
            # Add routes endpoint state if it doesn't exist
            if "routes" not in endpoint_states and "routes" in resources_by_endpoint:
                endpoint_states["routes"] = EndpointState(
                    endpoint="routes",
                    up=True,
                    error_total=0,
                    last_error_message=None,
                    last_error_at=None,
                    last_success_at=captured_at,
                    last_duration_seconds=0,
                )

        # 3. Ensure targets endpoint state exists, and deduplicate
        if "targets" in resources_by_endpoint:
            # Deduplication: keep only one entry per target id
            seen_ids = set()
            unique_targets = []
            for target in reversed(resources_by_endpoint["targets"]):
                target_id = target.get("id")
                if target_id not in seen_ids:
                    seen_ids.add(target_id)
                    unique_targets.append(target)
            # Reverse to restore original order
            resources_by_endpoint["targets"] = list(reversed(unique_targets))
            if "targets" not in endpoint_states:
                endpoint_states["targets"] = EndpointState(
                    endpoint="targets",
                    up=True,
                    error_total=0,
                    last_error_message=None,
                    last_error_at=None,
                    last_success_at=captured_at,
                    last_duration_seconds=0,
                )

        success = success_count > 0
        error = "; ".join(errors) if errors else None

        snapshot = Snapshot(
            captured_at=captured_at,
            resources_by_endpoint=resources_by_endpoint,
            endpoint_durations=endpoint_durations,
            endpoint_states=endpoint_states,
            scrape_duration_seconds=monotonic() - started,
            success=success,
            error=error,
        )

        with self._lock:
            self._snapshot = snapshot
            self._endpoint_states = endpoint_states
            if success:
                self._last_success_at = captured_at

    def get_snapshot(self) -> Snapshot | None:
        with self._lock:
            return self._snapshot

    def get_debug_snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            if self._snapshot is None:
                return None
            endpoint_states = {
                endpoint: {
                    "up": state.up,
                    "error_total": state.error_total,
                    "last_error_message": state.last_error_message,
                    "last_error_at": (
                        state.last_error_at.isoformat() if state.last_error_at else None
                    ),
                    "last_success_at": (
                        state.last_success_at.isoformat() if state.last_success_at else None
                    ),
                    "last_duration_seconds": state.last_duration_seconds,
                }
                for endpoint, state in self._snapshot.endpoint_states.items()
            }
            resource_counts = {
                endpoint: len(resources)
                for endpoint, resources in self._snapshot.resources_by_endpoint.items()
            }
            return {
                "captured_at": self._snapshot.captured_at.isoformat(),
                "success": self._snapshot.success,
                "error": self._snapshot.error,
                "scrape_duration_seconds": self._snapshot.scrape_duration_seconds,
                "resource_counts": resource_counts,
                "endpoint_states": endpoint_states,
            }

    def is_ready(self) -> bool:
        with self._lock:
            if self._last_success_at is None:
                return False
            stale_after = timedelta(
                seconds=self._config.poll_interval_seconds * self._config.ready_stale_factor
            )
            return datetime.now(timezone.utc) - self._last_success_at <= stale_after

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self._config.poll_interval_seconds):
            self.refresh()
