from __future__ import annotations

import logging
import random
import threading
from dataclasses import dataclass
from time import monotonic, sleep
from typing import Any
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import AppConfig

LOGGER = logging.getLogger(__name__)


class RequestRateLimiter:
    def __init__(self, qps_limit: float) -> None:
        self._lock = threading.Lock()
        self._qps_limit = qps_limit
        self._min_interval = 0.0 if qps_limit <= 0 else 1.0 / qps_limit
        self._next_allowed = 0.0

    def acquire(self) -> None:
        if self._min_interval <= 0:
            return
        wait_seconds = 0.0
        with self._lock:
            now = monotonic()
            if now < self._next_allowed:
                wait_seconds = self._next_allowed - now
                self._next_allowed += self._min_interval
            else:
                self._next_allowed = now + self._min_interval
        if wait_seconds > 0:
            sleep(wait_seconds)


@dataclass(frozen=True)
class FetchResult:
    endpoint: str
    resources: list[dict[str, Any]]
    duration_seconds: float


class KongClient:
    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._session = requests.Session()
        self._rate_limiter = RequestRateLimiter(config.qps_limit)

        retry = Retry(
            total=config.max_retries,
            connect=config.max_retries,
            read=config.max_retries,
            backoff_factor=config.backoff_factor,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=50)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

        if config.kong_admin_token:
            self._session.headers.update({"Kong-Admin-Token": config.kong_admin_token})
        if config.kong_admin_basic_auth:
            self._session.headers.update({"Authorization": f"Basic {config.kong_admin_basic_auth}"})

        # Configure proxy settings
        if config.kong_no_proxy:
            self._session.trust_env = False
            self._proxies: dict[str, str] | None = None
        else:
            self._proxies = {}
            if config.kong_http_proxy:
                self._proxies["http"] = config.kong_http_proxy
            if config.kong_https_proxy:
                self._proxies["https"] = config.kong_https_proxy
            if not self._proxies:
                self._proxies = None

    def fetch_all(self, endpoint: str) -> FetchResult:
        start = monotonic()
        endpoint = endpoint.strip("/")
        if self._config.kong_workspace:
            base_path = f"{self._config.kong_workspace.strip('/')}/{endpoint}"
        else:
            base_path = endpoint
        next_url: str | None = self._absolute_url(base_path)
        resources: list[dict[str, Any]] = []

        while next_url:
            payload = self._get_json(next_url)
            page_resources = payload.get("data")
            if isinstance(page_resources, list):
                resources.extend([item for item in page_resources if isinstance(item, dict)])
            elif isinstance(payload, dict):
                resources.append(payload)
                break
            next_field = payload.get("next")
            next_url = self._resolve_next(next_field)

        return FetchResult(
            endpoint=endpoint,
            resources=resources,
            duration_seconds=monotonic() - start,
        )

    def check_health(self) -> dict[str, Any]:
        return self._get_json(self._absolute_url("status"))

    def _get_json(self, url: str) -> dict[str, Any]:
        self._rate_limiter.acquire()
        if self._config.request_jitter_seconds > 0:
            sleep(random.uniform(0, self._config.request_jitter_seconds))
        verify: bool | str = self._config.kong_verify_tls
        if self._config.kong_ca_cert:
            verify = self._config.kong_ca_cert
        cert: Any = None
        if self._config.kong_client_cert and self._config.kong_client_key:
            cert = (self._config.kong_client_cert, self._config.kong_client_key)
        elif self._config.kong_client_cert:
            cert = self._config.kong_client_cert

        start = monotonic()
        LOGGER.info(
            "requesting_kong_admin_api",
            extra={
                "url": url,
                "event": "request_start",
            },
        )

        response = self._session.get(
            url,
            timeout=(
                self._config.kong_connect_timeout_seconds,
                self._config.kong_read_timeout_seconds,
            ),
            verify=verify,
            cert=cert,
            proxies=self._proxies,
        )
        duration = monotonic() - start

        LOGGER.info(
            "kong_admin_api_response",
            extra={
                "url": url,
                "status_code": response.status_code,
                "duration_seconds": f"{duration:.3f}",
                "event": "request_complete",
            },
        )

        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            return {}
        return payload

    def _resolve_next(self, next_field: Any) -> str | None:
        if not next_field:
            return None
        if not isinstance(next_field, str):
            return None
        if next_field.startswith("http://") or next_field.startswith("https://"):
            return next_field
        return self._absolute_url(next_field)

    def _absolute_url(self, path: str) -> str:
        return urljoin(f"{self._config.kong_admin_url}/", path.lstrip("/"))
