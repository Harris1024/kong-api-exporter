from __future__ import annotations

from typing import Any
from unittest.mock import Mock

from kong_api_exporter.config import AppConfig
from kong_api_exporter.kong_client import KongClient


def _config() -> AppConfig:
    return AppConfig(
        kong_admin_url="http://kong-admin:8001",
        kong_admin_token=None,
        kong_admin_token_file=None,
        kong_admin_basic_auth=None,
        kong_admin_basic_auth_file=None,
        kong_workspace="default",
        kong_verify_tls=True,
        kong_ca_cert=None,
        kong_client_cert=None,
        kong_client_key=None,
        kong_no_proxy=False,
        kong_http_proxy=None,
        kong_https_proxy=None,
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
        endpoint_error_include_message=False,
        enable_resource_info=True,
        resource_info_include_upstream_targets=True,
        resource_endpoints=["services"],
    )


def _response(payload: dict[str, Any]) -> Mock:
    r = Mock()
    r.json.return_value = payload
    r.raise_for_status.return_value = None
    return r


def test_fetch_all_handles_pagination() -> None:
    client = KongClient(_config())
    first_page = _response(
        {
            "data": [{"id": "svc-1", "name": "service-1"}],
            "next": "/default/services?offset=abc",
        }
    )
    second_page = _response({"data": [{"id": "svc-2", "name": "service-2"}]})
    client._session.get = Mock(side_effect=[first_page, second_page])  # type: ignore[method-assign]

    result = client.fetch_all("services")

    assert result.endpoint == "services"
    assert [item["id"] for item in result.resources] == ["svc-1", "svc-2"]


def test_fetch_all_handles_single_object_payload() -> None:
    client = KongClient(_config())
    payload = _response({"database": {"reachable": True}})
    client._session.get = Mock(return_value=payload)  # type: ignore[method-assign]

    result = client.fetch_all("status")

    assert len(result.resources) == 1
    assert "database" in result.resources[0]


def test_client_sets_basic_auth_header() -> None:
    config = _config()
    config_with_basic = AppConfig(
        kong_admin_url=config.kong_admin_url,
        kong_admin_token=config.kong_admin_token,
        kong_admin_token_file=config.kong_admin_token_file,
        kong_admin_basic_auth="dXNlcjpwYXNzd29yZA==",
        kong_admin_basic_auth_file=None,
        kong_workspace=config.kong_workspace,
        kong_verify_tls=config.kong_verify_tls,
        kong_ca_cert=config.kong_ca_cert,
        kong_client_cert=config.kong_client_cert,
        kong_client_key=config.kong_client_key,
        kong_no_proxy=config.kong_no_proxy,
        kong_http_proxy=config.kong_http_proxy,
        kong_https_proxy=config.kong_https_proxy,
        kong_timeout_seconds=config.kong_timeout_seconds,
        kong_connect_timeout_seconds=config.kong_connect_timeout_seconds,
        kong_read_timeout_seconds=config.kong_read_timeout_seconds,
        poll_interval_seconds=config.poll_interval_seconds,
        max_retries=config.max_retries,
        backoff_factor=config.backoff_factor,
        max_workers=config.max_workers,
        qps_limit=config.qps_limit,
        request_jitter_seconds=config.request_jitter_seconds,
        listen_host=config.listen_host,
        listen_port=config.listen_port,
        log_level=config.log_level,
        ready_stale_factor=config.ready_stale_factor,
        enable_debug_snapshot_endpoint=config.enable_debug_snapshot_endpoint,
        endpoint_error_include_message=config.endpoint_error_include_message,
        enable_resource_info=config.enable_resource_info,
        resource_info_include_name=config.resource_info_include_name,
        resource_info_include_tags=config.resource_info_include_tags,
        resource_info_include_upstream_targets=config.resource_info_include_upstream_targets,
        resource_endpoints=config.resource_endpoints,
    )
    client = KongClient(config_with_basic)
    assert client._session.headers.get("Authorization") == "Basic dXNlcjpwYXNzd29yZA=="


def test_client_sets_both_token_and_basic_auth() -> None:
    config = _config()
    config_with_both = AppConfig(
        kong_admin_url=config.kong_admin_url,
        kong_admin_token="kong-token-123",
        kong_admin_token_file=None,
        kong_admin_basic_auth="dXNlcjpwYXNzd29yZA==",
        kong_admin_basic_auth_file=None,
        kong_workspace=config.kong_workspace,
        kong_verify_tls=config.kong_verify_tls,
        kong_ca_cert=config.kong_ca_cert,
        kong_client_cert=config.kong_client_cert,
        kong_client_key=config.kong_client_key,
        kong_no_proxy=config.kong_no_proxy,
        kong_http_proxy=config.kong_http_proxy,
        kong_https_proxy=config.kong_https_proxy,
        kong_timeout_seconds=config.kong_timeout_seconds,
        kong_connect_timeout_seconds=config.kong_connect_timeout_seconds,
        kong_read_timeout_seconds=config.kong_read_timeout_seconds,
        poll_interval_seconds=config.poll_interval_seconds,
        max_retries=config.max_retries,
        backoff_factor=config.backoff_factor,
        max_workers=config.max_workers,
        qps_limit=config.qps_limit,
        request_jitter_seconds=config.request_jitter_seconds,
        listen_host=config.listen_host,
        listen_port=config.listen_port,
        log_level=config.log_level,
        ready_stale_factor=config.ready_stale_factor,
        enable_debug_snapshot_endpoint=config.enable_debug_snapshot_endpoint,
        endpoint_error_include_message=config.endpoint_error_include_message,
        enable_resource_info=config.enable_resource_info,
        resource_info_include_name=config.resource_info_include_name,
        resource_info_include_tags=config.resource_info_include_tags,
        resource_info_include_upstream_targets=config.resource_info_include_upstream_targets,
        resource_endpoints=config.resource_endpoints,
    )
    client = KongClient(config_with_both)
    assert client._session.headers.get("Kong-Admin-Token") == "kong-token-123"
    assert client._session.headers.get("Authorization") == "Basic dXNlcjpwYXNzd29yZA=="


def test_client_no_proxy_disables_trust_env() -> None:
    config = _config()
    config_with_no_proxy = AppConfig(
        kong_admin_url=config.kong_admin_url,
        kong_admin_token=config.kong_admin_token,
        kong_admin_token_file=config.kong_admin_token_file,
        kong_admin_basic_auth=config.kong_admin_basic_auth,
        kong_admin_basic_auth_file=config.kong_admin_basic_auth_file,
        kong_workspace=config.kong_workspace,
        kong_verify_tls=config.kong_verify_tls,
        kong_ca_cert=config.kong_ca_cert,
        kong_client_cert=config.kong_client_cert,
        kong_client_key=config.kong_client_key,
        kong_no_proxy=True,
        kong_http_proxy=None,
        kong_https_proxy=None,
        kong_timeout_seconds=config.kong_timeout_seconds,
        kong_connect_timeout_seconds=config.kong_connect_timeout_seconds,
        kong_read_timeout_seconds=config.kong_read_timeout_seconds,
        poll_interval_seconds=config.poll_interval_seconds,
        max_retries=config.max_retries,
        backoff_factor=config.backoff_factor,
        max_workers=config.max_workers,
        qps_limit=config.qps_limit,
        request_jitter_seconds=config.request_jitter_seconds,
        listen_host=config.listen_host,
        listen_port=config.listen_port,
        log_level=config.log_level,
        ready_stale_factor=config.ready_stale_factor,
        enable_debug_snapshot_endpoint=config.enable_debug_snapshot_endpoint,
        endpoint_error_include_message=config.endpoint_error_include_message,
        enable_resource_info=config.enable_resource_info,
        resource_info_include_name=config.resource_info_include_name,
        resource_info_include_tags=config.resource_info_include_tags,
        resource_info_include_upstream_targets=config.resource_info_include_upstream_targets,
        resource_endpoints=config.resource_endpoints,
    )
    client = KongClient(config_with_no_proxy)
    assert client._session.trust_env is False
    assert client._proxies is None


def test_client_sets_http_proxy() -> None:
    config = _config()
    config_with_proxy = AppConfig(
        kong_admin_url=config.kong_admin_url,
        kong_admin_token=config.kong_admin_token,
        kong_admin_token_file=config.kong_admin_token_file,
        kong_admin_basic_auth=config.kong_admin_basic_auth,
        kong_admin_basic_auth_file=config.kong_admin_basic_auth_file,
        kong_workspace=config.kong_workspace,
        kong_verify_tls=config.kong_verify_tls,
        kong_ca_cert=config.kong_ca_cert,
        kong_client_cert=config.kong_client_cert,
        kong_client_key=config.kong_client_key,
        kong_no_proxy=False,
        kong_http_proxy="http://proxy:8080",
        kong_https_proxy=None,
        kong_timeout_seconds=config.kong_timeout_seconds,
        kong_connect_timeout_seconds=config.kong_connect_timeout_seconds,
        kong_read_timeout_seconds=config.kong_read_timeout_seconds,
        poll_interval_seconds=config.poll_interval_seconds,
        max_retries=config.max_retries,
        backoff_factor=config.backoff_factor,
        max_workers=config.max_workers,
        qps_limit=config.qps_limit,
        request_jitter_seconds=config.request_jitter_seconds,
        listen_host=config.listen_host,
        listen_port=config.listen_port,
        log_level=config.log_level,
        ready_stale_factor=config.ready_stale_factor,
        enable_debug_snapshot_endpoint=config.enable_debug_snapshot_endpoint,
        endpoint_error_include_message=config.endpoint_error_include_message,
        enable_resource_info=config.enable_resource_info,
        resource_info_include_name=config.resource_info_include_name,
        resource_info_include_tags=config.resource_info_include_tags,
        resource_info_include_upstream_targets=config.resource_info_include_upstream_targets,
        resource_endpoints=config.resource_endpoints,
    )
    client = KongClient(config_with_proxy)
    assert client._session.trust_env is True
    assert client._proxies == {"http": "http://proxy:8080"}


def test_client_sets_both_proxies() -> None:
    config = _config()
    config_with_proxy = AppConfig(
        kong_admin_url=config.kong_admin_url,
        kong_admin_token=config.kong_admin_token,
        kong_admin_token_file=config.kong_admin_token_file,
        kong_admin_basic_auth=config.kong_admin_basic_auth,
        kong_admin_basic_auth_file=config.kong_admin_basic_auth_file,
        kong_workspace=config.kong_workspace,
        kong_verify_tls=config.kong_verify_tls,
        kong_ca_cert=config.kong_ca_cert,
        kong_client_cert=config.kong_client_cert,
        kong_client_key=config.kong_client_key,
        kong_no_proxy=False,
        kong_http_proxy="http://proxy:8080",
        kong_https_proxy="http://proxy:8443",
        kong_timeout_seconds=config.kong_timeout_seconds,
        kong_connect_timeout_seconds=config.kong_connect_timeout_seconds,
        kong_read_timeout_seconds=config.kong_read_timeout_seconds,
        poll_interval_seconds=config.poll_interval_seconds,
        max_retries=config.max_retries,
        backoff_factor=config.backoff_factor,
        max_workers=config.max_workers,
        qps_limit=config.qps_limit,
        request_jitter_seconds=config.request_jitter_seconds,
        listen_host=config.listen_host,
        listen_port=config.listen_port,
        log_level=config.log_level,
        ready_stale_factor=config.ready_stale_factor,
        enable_debug_snapshot_endpoint=config.enable_debug_snapshot_endpoint,
        endpoint_error_include_message=config.endpoint_error_include_message,
        enable_resource_info=config.enable_resource_info,
        resource_info_include_name=config.resource_info_include_name,
        resource_info_include_tags=config.resource_info_include_tags,
        resource_info_include_upstream_targets=config.resource_info_include_upstream_targets,
        resource_endpoints=config.resource_endpoints,
    )
    client = KongClient(config_with_proxy)
    assert client._proxies == {
        "http": "http://proxy:8080",
        "https": "http://proxy:8443",
    }
