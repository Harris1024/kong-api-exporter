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
