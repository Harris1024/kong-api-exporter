from __future__ import annotations

from pathlib import Path

from pytest import MonkeyPatch

from kong_api_exporter.config import AppConfig


def test_config_reads_token_from_file(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("super-secret-token\n", encoding="utf-8")
    monkeypatch.setenv("KONG_ADMIN_TOKEN_FILE", str(token_file))
    monkeypatch.delenv("KONG_ADMIN_TOKEN", raising=False)

    config = AppConfig.from_env()

    assert config.kong_admin_token == "super-secret-token"
    assert config.kong_admin_token_file == str(token_file)


def test_config_timeout_fallback(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("KONG_TIMEOUT_SECONDS", "9")
    monkeypatch.delenv("KONG_CONNECT_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("KONG_READ_TIMEOUT_SECONDS", raising=False)

    config = AppConfig.from_env()

    assert config.kong_connect_timeout_seconds == 9
    assert config.kong_read_timeout_seconds == 9


def test_config_reads_basic_auth_from_env(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("KONG_ADMIN_BASIC_AUTH", "dXNlcjpwYXNzd29yZA==")
    monkeypatch.delenv("KONG_ADMIN_BASIC_AUTH_FILE", raising=False)

    config = AppConfig.from_env()

    assert config.kong_admin_basic_auth == "dXNlcjpwYXNzd29yZA=="
    assert config.kong_admin_basic_auth_file is None


def test_config_reads_basic_auth_from_file(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    auth_file = tmp_path / "basic-auth"
    auth_file.write_text("dXNlcjpwYXNzd29yZA==\n", encoding="utf-8")
    monkeypatch.setenv("KONG_ADMIN_BASIC_AUTH_FILE", str(auth_file))
    monkeypatch.delenv("KONG_ADMIN_BASIC_AUTH", raising=False)

    config = AppConfig.from_env()

    assert config.kong_admin_basic_auth == "dXNlcjpwYXNzd29yZA=="
    assert config.kong_admin_basic_auth_file == str(auth_file)


def test_config_basic_auth_file_precedence(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    auth_file = tmp_path / "basic-auth"
    auth_file.write_text("from-file-123\n", encoding="utf-8")
    monkeypatch.setenv("KONG_ADMIN_BASIC_AUTH_FILE", str(auth_file))
    monkeypatch.setenv("KONG_ADMIN_BASIC_AUTH", "from-env-456")

    config = AppConfig.from_env()

    assert config.kong_admin_basic_auth == "from-file-123"
    assert config.kong_admin_basic_auth_file == str(auth_file)


def test_config_proxy_defaults(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("KONG_NO_PROXY", raising=False)
    monkeypatch.delenv("KONG_HTTP_PROXY", raising=False)
    monkeypatch.delenv("KONG_HTTPS_PROXY", raising=False)

    config = AppConfig.from_env()

    assert config.kong_no_proxy is False
    assert config.kong_http_proxy is None
    assert config.kong_https_proxy is None


def test_config_no_proxy_true(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("KONG_NO_PROXY", "true")

    config = AppConfig.from_env()

    assert config.kong_no_proxy is True


def test_config_reads_http_proxy(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("KONG_HTTP_PROXY", "http://proxy.example.com:8080")
    monkeypatch.delenv("KONG_HTTPS_PROXY", raising=False)

    config = AppConfig.from_env()

    assert config.kong_http_proxy == "http://proxy.example.com:8080"
    assert config.kong_https_proxy is None


def test_config_reads_https_proxy(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("KONG_HTTP_PROXY", raising=False)
    monkeypatch.setenv("KONG_HTTPS_PROXY", "http://proxy.example.com:8443")

    config = AppConfig.from_env()

    assert config.kong_http_proxy is None
    assert config.kong_https_proxy == "http://proxy.example.com:8443"


def test_config_reads_both_proxies(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("KONG_HTTP_PROXY", "http://proxy.example.com:8080")
    monkeypatch.setenv("KONG_HTTPS_PROXY", "http://proxy.example.com:8443")

    config = AppConfig.from_env()

    assert config.kong_http_proxy == "http://proxy.example.com:8080"
    assert config.kong_https_proxy == "http://proxy.example.com:8443"


def test_config_resource_include_upstream_targets_default(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("KONG_EXPORTER_RESOURCE_INFO_INCLUDE_UPSTREAM_TARGETS", raising=False)

    config = AppConfig.from_env()

    assert config.resource_info_include_upstream_targets is True
