from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _read_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _read_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    return float(raw)


def _read_optional_float(name: str) -> float | None:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    return float(raw)


def _read_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    return int(raw)


def _read_endpoints(defaults: list[str]) -> list[str]:
    raw = os.getenv("KONG_EXPORTER_RESOURCE_ENDPOINTS")
    if raw is None or not raw.strip():
        return defaults
    return [item.strip().strip("/") for item in raw.split(",") if item.strip()]


def _read_token_from_file(path: str | None) -> str | None:
    if path is None or not path.strip():
        return None
    token = Path(path).read_text(encoding="utf-8").strip()
    return token if token else None


@dataclass(frozen=True)
class AppConfig:
    kong_admin_url: str
    kong_admin_token: str | None
    kong_admin_token_file: str | None
    kong_admin_basic_auth: str | None
    kong_admin_basic_auth_file: str | None
    kong_workspace: str | None
    kong_verify_tls: bool
    kong_ca_cert: str | None
    kong_client_cert: str | None
    kong_client_key: str | None
    kong_no_proxy: bool
    kong_http_proxy: str | None
    kong_https_proxy: str | None
    kong_timeout_seconds: float
    kong_connect_timeout_seconds: float
    kong_read_timeout_seconds: float
    poll_interval_seconds: float
    max_retries: int
    backoff_factor: float
    max_workers: int
    qps_limit: float
    request_jitter_seconds: float
    listen_host: str
    listen_port: int
    log_level: str
    ready_stale_factor: int
    enable_debug_snapshot_endpoint: bool
    endpoint_error_include_message: bool
    enable_resource_info: bool
    resource_info_include_name: bool
    resource_info_include_tags: bool
    resource_endpoints: list[str]

    @classmethod
    def from_env(cls) -> AppConfig:
        defaults = [
            "services",
            "routes",
            "consumers",
            "plugins",
            "upstreams",
            "targets",
            "certificates",
            "snis",
            "ca_certificates",
            "vaults",
        ]
        timeout_seconds = _read_float("KONG_TIMEOUT_SECONDS", 10.0)
        connect_timeout_seconds = _read_optional_float("KONG_CONNECT_TIMEOUT_SECONDS")
        read_timeout_seconds = _read_optional_float("KONG_READ_TIMEOUT_SECONDS")
        token_file = os.getenv("KONG_ADMIN_TOKEN_FILE")
        token = _read_token_from_file(token_file) or os.getenv("KONG_ADMIN_TOKEN")
        basic_auth_file = os.getenv("KONG_ADMIN_BASIC_AUTH_FILE")
        basic_auth = _read_token_from_file(basic_auth_file) or os.getenv("KONG_ADMIN_BASIC_AUTH")
        return cls(
            kong_admin_url=os.getenv("KONG_ADMIN_URL", "http://127.0.0.1:8001").rstrip("/"),
            kong_admin_token=token,
            kong_admin_token_file=token_file,
            kong_admin_basic_auth=basic_auth,
            kong_admin_basic_auth_file=basic_auth_file,
            kong_workspace=os.getenv("KONG_WORKSPACE"),
            kong_verify_tls=_read_bool("KONG_VERIFY_TLS", True),
            kong_ca_cert=os.getenv("KONG_CA_CERT"),
            kong_client_cert=os.getenv("KONG_CLIENT_CERT"),
            kong_client_key=os.getenv("KONG_CLIENT_KEY"),
            kong_no_proxy=_read_bool("KONG_NO_PROXY", False),
            kong_http_proxy=os.getenv("KONG_HTTP_PROXY"),
            kong_https_proxy=os.getenv("KONG_HTTPS_PROXY"),
            kong_timeout_seconds=timeout_seconds,
            kong_connect_timeout_seconds=connect_timeout_seconds or timeout_seconds,
            kong_read_timeout_seconds=read_timeout_seconds or timeout_seconds,
            poll_interval_seconds=_read_float("KONG_EXPORTER_POLL_INTERVAL_SECONDS", 30.0),
            max_retries=_read_int("KONG_EXPORTER_MAX_RETRIES", 3),
            backoff_factor=_read_float("KONG_EXPORTER_BACKOFF_FACTOR", 0.5),
            max_workers=_read_int("KONG_EXPORTER_MAX_WORKERS", 10),
            qps_limit=_read_float("KONG_EXPORTER_QPS_LIMIT", 0),
            request_jitter_seconds=_read_float("KONG_EXPORTER_REQUEST_JITTER_SECONDS", 0),
            listen_host=os.getenv("KONG_EXPORTER_HOST", "0.0.0.0"),
            listen_port=_read_int("KONG_EXPORTER_PORT", 9800),
            log_level=os.getenv("KONG_EXPORTER_LOG_LEVEL", "INFO"),
            ready_stale_factor=_read_int("KONG_EXPORTER_READY_STALE_FACTOR", 3),
            enable_debug_snapshot_endpoint=_read_bool(
                "KONG_EXPORTER_ENABLE_DEBUG_SNAPSHOT_ENDPOINT",
                False,
            ),
            endpoint_error_include_message=_read_bool(
                "KONG_EXPORTER_ENDPOINT_ERROR_INCLUDE_MESSAGE",
                False,
            ),
            enable_resource_info=_read_bool("KONG_EXPORTER_ENABLE_RESOURCE_INFO", True),
            resource_info_include_name=_read_bool(
                "KONG_EXPORTER_RESOURCE_INFO_INCLUDE_NAME",
                False,
            ),
            resource_info_include_tags=_read_bool(
                "KONG_EXPORTER_RESOURCE_INFO_INCLUDE_TAGS",
                False,
            ),
            resource_endpoints=_read_endpoints(defaults),
        )
