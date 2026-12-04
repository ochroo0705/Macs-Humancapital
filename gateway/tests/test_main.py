from __future__ import annotations

import logging
from pathlib import Path

import pytest

import gateway.__main__ as entry
from gateway.__main__ import build_run_kwargs
from gateway.tests.conftest import BASE_DOMAIN

BASE_ENV = {"GATEWAY_BASE_DOMAIN": "hr.example.test", "GATEWAY_REGISTRY": "registry.sqlite3"}


def _tls_files(tmp_path: Path) -> tuple[Path, Path]:
    cert = tmp_path / "fullchain.pem"
    key = tmp_path / "privkey.pem"
    cert.write_text("CERT-BODY-MARKER", encoding="utf-8")
    key.write_text("KEY-BODY-MARKER", encoding="utf-8")
    return cert, key


@pytest.fixture
def no_logging_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() calls logging.basicConfig; stub it so the test does not change the process's logging."""
    monkeypatch.setattr(entry.logging, "basicConfig", lambda **kwargs: None)


def test_tls_both_set_adds_ssl_kwargs(tmp_path: Path) -> None:
    cert, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": str(cert), "GATEWAY_TLS_KEY": str(key)}

    kwargs = build_run_kwargs(env)

    assert kwargs["ssl_certfile"] == str(cert)
    assert kwargs["ssl_keyfile"] == str(key)


def test_tls_only_cert_exits(tmp_path: Path) -> None:
    cert, _ = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": str(cert)}

    with pytest.raises(SystemExit, match="GATEWAY_TLS_KEY") as info:
        build_run_kwargs(env)

    assert "CERT-BODY-MARKER" not in str(info.value)
    assert str(cert) not in str(info.value)


def test_tls_only_key_exits(tmp_path: Path) -> None:
    _, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_KEY": str(key)}

    with pytest.raises(SystemExit, match="GATEWAY_TLS_CERT") as info:
        build_run_kwargs(env)

    assert "KEY-BODY-MARKER" not in str(info.value)
    assert str(key) not in str(info.value)


def test_tls_missing_file_exits(tmp_path: Path) -> None:
    cert, key = _tls_files(tmp_path)
    missing = tmp_path / "does-not-exist.pem"
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": str(missing), "GATEWAY_TLS_KEY": str(key)}

    with pytest.raises(SystemExit, match="GATEWAY_TLS_CERT") as info:
        build_run_kwargs(env)

    assert str(missing) not in str(info.value)
    assert "KEY-BODY-MARKER" not in str(info.value)


def test_tls_unset_keeps_plain_http(tmp_path: Path) -> None:
    kwargs = build_run_kwargs(dict(BASE_ENV))

    assert "ssl_certfile" not in kwargs
    assert "ssl_keyfile" not in kwargs


def test_access_log_still_false_with_tls(tmp_path: Path) -> None:
    cert, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": str(cert), "GATEWAY_TLS_KEY": str(key)}

    kwargs = build_run_kwargs(env)

    assert kwargs["access_log"] is False
    assert kwargs["proxy_headers"] is False


def test_tls_empty_cert_string_is_treated_as_unset(tmp_path: Path) -> None:
    # Decision: an empty or blank value counts as unset (values are stripped), so cert="" with a key set
    # is the one-of-two case and exits naming GATEWAY_TLS_CERT.
    _, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": "", "GATEWAY_TLS_KEY": str(key)}

    with pytest.raises(SystemExit, match="GATEWAY_TLS_CERT") as info:
        build_run_kwargs(env)

    assert "KEY-BODY-MARKER" not in str(info.value)


def test_tls_directory_path_exits(tmp_path: Path) -> None:
    # A directory is not a regular file, so Path.is_file() is False and the run exits naming the variable.
    _, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": str(tmp_path), "GATEWAY_TLS_KEY": str(key)}

    with pytest.raises(SystemExit, match="GATEWAY_TLS_CERT") as info:
        build_run_kwargs(env)

    assert str(tmp_path) not in str(info.value)


def test_tls_surrounding_spaces_are_stripped(tmp_path: Path) -> None:
    # Decision: leading and trailing spaces are stripped from the TLS paths before the file check and before
    # the kwargs are built, so the stored path is the stripped one.
    cert, key = _tls_files(tmp_path)
    env = {**BASE_ENV, "GATEWAY_TLS_CERT": f"  {cert}  ", "GATEWAY_TLS_KEY": f" {key}\t"}

    kwargs = build_run_kwargs(env)

    assert kwargs["ssl_certfile"] == str(cert)
    assert kwargs["ssl_keyfile"] == str(key)


def test_main_passes_tls_kwargs_to_uvicorn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_logging_config: None
) -> None:
    cert, key = _tls_files(tmp_path)
    captured: dict = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kwargs: captured.update(kwargs))
    monkeypatch.delenv("GATEWAY_MODE", raising=False)
    monkeypatch.delenv("GATEWAY_HOST", raising=False)
    monkeypatch.delenv("GATEWAY_PORT", raising=False)
    monkeypatch.setenv("GATEWAY_BASE_DOMAIN", BASE_DOMAIN)
    monkeypatch.setenv("GATEWAY_REGISTRY", str(tmp_path / "registry.sqlite3"))
    monkeypatch.setenv("GATEWAY_TLS_CERT", str(cert))
    monkeypatch.setenv("GATEWAY_TLS_KEY", str(key))

    entry.main()

    assert captured["ssl_certfile"] == str(cert)
    assert captured["ssl_keyfile"] == str(key)
    assert captured["access_log"] is False
    assert captured["proxy_headers"] is False
    assert logging.getLogger("httpx2").level == logging.WARNING
    assert logging.getLogger("httpcore2").level == logging.WARNING
