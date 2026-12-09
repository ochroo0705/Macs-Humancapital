"""The hc_tenant_setup management command, run with call_command on tmp_path. No database access."""

import io
import os
import stat
from pathlib import Path
from typing import Any

import httpx2
import pytest
from django.core.management import CommandError, call_command

import api.management.commands.hc_tenant_setup as command_module
from api.tenant_setup import report_version

TOKEN = "tok-9f3c1a7e5b2d4c60"  # noqa: S105 (fake test token)


def _run(tmp_path: Path, *extra: str, token_arg: bool = True) -> tuple[str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    args = [
        "--slug",
        "acme",
        "--base-domain",
        "example.org",
        "--relay-host",
        "relay.example.org",
        "--env-file",
        str(tmp_path / ".env"),
        "--out",
        str(tmp_path / "hc_tenant"),
        *extra,
    ]
    if token_arg:
        args += ["--token", TOKEN]
    call_command("hc_tenant_setup", *args, stdout=out_buf, stderr=err_buf)
    return out_buf.getvalue(), err_buf.getvalue()


def _no_registry(*args: Any, **kwargs: Any) -> int:
    raise AssertionError("the registry must not be contacted")


def test_command_writes_env_and_frpc_once(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("DJANGO_DEBUG=0\n", encoding="utf-8")
    _run(tmp_path)
    env_once = (tmp_path / ".env").read_text(encoding="utf-8")
    frpc_once = (tmp_path / "hc_tenant" / "frpc.toml").read_text(encoding="utf-8")

    _run(tmp_path)
    env_twice = (tmp_path / ".env").read_text(encoding="utf-8")
    frpc_twice = (tmp_path / "hc_tenant" / "frpc.toml").read_text(encoding="utf-8")

    assert env_twice == env_once
    assert frpc_twice == frpc_once
    assert env_once.count("# BEGIN hc_tenant_setup") == 1
    assert env_once.startswith("DJANGO_DEBUG=0\n")
    assert "DJANGO_ALLOWED_HOSTS=acme.example.org,127.0.0.1,localhost" in env_once
    assert "DJANGO_CSRF_TRUSTED_ORIGINS=https://acme.example.org" in env_once
    assert "AUDIT_TRUSTED_PROXY_HEADER=HTTP_X_HC_CLIENT_IP" in env_once
    assert "SECURE_PROXY_SSL_HEADER_NAME=HTTP_X_HC_FORWARDED_PROTO" in env_once
    assert 'subdomain = "acme"' in frpc_once
    assert f'token = "{TOKEN}"' in frpc_once


def test_frpc_rendered_with_slug_and_token(tmp_path: Path) -> None:
    _run(tmp_path, "--local-port", "8123")
    frpc = (tmp_path / "hc_tenant" / "frpc.toml").read_text(encoding="utf-8")
    assert 'serverAddr = "relay.example.org"' in frpc
    assert "serverPort = 7000" in frpc
    assert "localPort = 8123" in frpc
    assert "{{" not in frpc


def test_command_dry_run_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(command_module, "report_version", _no_registry)
    stdout, _ = _run(tmp_path, "--dry-run", "--registry-url", "https://gw.example.org")
    assert not (tmp_path / ".env").exists()
    assert not (tmp_path / "hc_tenant").exists()
    assert TOKEN not in stdout


def test_command_requires_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HC_TENANT_TOKEN", raising=False)
    with pytest.raises(CommandError):
        _run(tmp_path, token_arg=False)
    assert not (tmp_path / "hc_tenant").exists()


def test_command_reads_token_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HC_TENANT_TOKEN", TOKEN)
    stdout, stderr = _run(tmp_path, token_arg=False)
    assert f'token = "{TOKEN}"' in (tmp_path / "hc_tenant" / "frpc.toml").read_text(encoding="utf-8")
    assert TOKEN not in stdout + stderr


def test_command_never_prints_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[object, ...]] = []

    def fake_report(*args: object) -> int:
        calls.append(args)
        return 204

    monkeypatch.setattr(command_module, "report_version", fake_report)
    stdout, stderr = _run(tmp_path, "--registry-url", "https://gw.example.org")
    assert TOKEN not in stdout
    assert TOKEN not in stderr
    assert len(calls) == 1
    assert calls[0][0] == "https://gw.example.org"
    assert calls[0][1] == "acme"
    assert calls[0][2] == TOKEN  # the token goes to the helper only, never to the output


def test_command_bad_slug_refused(tmp_path: Path) -> None:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with pytest.raises(CommandError):
        call_command(
            "hc_tenant_setup",
            "--slug",
            "Bad_Slug",
            "--base-domain",
            "example.org",
            "--relay-host",
            "relay.example.org",
            "--env-file",
            str(tmp_path / ".env"),
            "--out",
            str(tmp_path / "hc_tenant"),
            "--token",
            TOKEN,
            stdout=out_buf,
            stderr=err_buf,
        )
    assert not (tmp_path / ".env").exists()
    assert not (tmp_path / "hc_tenant").exists()
    assert TOKEN not in out_buf.getvalue() + err_buf.getvalue()


def _call(tmp_path: Path, **overrides: str) -> None:
    args = {
        "--slug": "acme",
        "--base-domain": "example.org",
        "--relay-host": "relay.example.org",
        "--env-file": str(tmp_path / ".env"),
        "--out": str(tmp_path / "hc_tenant"),
        "--token": TOKEN,
    }
    for flag, value in overrides.items():
        args["--" + flag.lstrip("-")] = value
    argv: list[str] = []
    for flag, value in args.items():
        argv += [flag, value]
    call_command("hc_tenant_setup", *argv, stdout=io.StringIO(), stderr=io.StringIO())


@pytest.mark.parametrize("value", ["0", "65536", "abc", "-5"])
@pytest.mark.parametrize("flag", ["relay-port", "local-port"])
def test_command_refuses_bad_port(tmp_path: Path, flag: str, value: str) -> None:
    with pytest.raises(CommandError) as info:
        _call(tmp_path, **{flag: value})
    assert TOKEN not in str(info.value)
    assert not (tmp_path / "hc_tenant").exists()


@pytest.mark.parametrize(
    "domain", ["example.org bad", "example.org#x", 'example.org"', "example.org\n", "example.org,x", "Example.org"]
)
def test_command_refuses_bad_base_domain(tmp_path: Path, domain: str) -> None:
    with pytest.raises(CommandError) as info:
        _call(tmp_path, **{"base-domain": domain})
    assert TOKEN not in str(info.value)
    assert not (tmp_path / ".env").exists()
    assert not (tmp_path / "hc_tenant").exists()


@pytest.mark.parametrize("host", ["relay host", 'relay"x', "relay#x", "relay,x", "-relay"])
def test_command_refuses_bad_relay_host(tmp_path: Path, host: str) -> None:
    with pytest.raises(CommandError) as info:
        _call(tmp_path, **{"relay-host": host})
    assert TOKEN not in str(info.value)
    assert not (tmp_path / "hc_tenant").exists()


def test_token_absent_from_env_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SECRET_KEY=keep\n", encoding="utf-8")
    _run(tmp_path)
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert TOKEN not in env_text
    assert env_text.startswith("SECRET_KEY=keep\n")


def test_token_in_env_block_only_with_registry_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(command_module, "report_version", lambda *args, **kwargs: 204)
    _run(tmp_path)
    assert TOKEN not in (tmp_path / ".env").read_text(encoding="utf-8")

    _run(tmp_path, "--registry-url", "https://gw.example.org")
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    begin = env_text.index("# BEGIN hc_tenant_setup")
    end = env_text.index("# END hc_tenant_setup")
    assert TOKEN not in env_text[:begin] + env_text[end:]
    assert f"HC_TENANT_TOKEN={TOKEN}" in env_text[begin:end]


def test_frpc_permissions_and_secret_line(tmp_path: Path) -> None:
    stdout, _ = _run(tmp_path)
    assert "frpc.toml holds the tunnel secret: restrict its folder to the service account (Windows: icacls)" in stdout
    if os.name == "posix":
        mode = stat.S_IMODE(os.stat(tmp_path / "hc_tenant" / "frpc.toml").st_mode)
        assert mode == 0o600


def test_failed_replace_keeps_original_env_and_leaves_no_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    original = b"SECRET_KEY=keep\r\nDJANGO_DEBUG=0\r\n"
    env.write_bytes(original)

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(CommandError, match="could not write"):
        _run(tmp_path)
    assert env.read_bytes() == original
    assert not (tmp_path / "hc_tenant" / "frpc.toml").exists()
    leftovers = [p.name for p in tmp_path.rglob("*") if p.name.endswith(".tmp")]
    assert leftovers == []


def _patched_report(monkeypatch: pytest.MonkeyPatch, transport: httpx2.MockTransport) -> None:
    client = httpx2.Client(transport=transport)

    def fake(registry_url: str, slug: str, token: str, backend_version: str, api_version: int) -> int:
        return report_version(registry_url, slug, token, backend_version, api_version, client=client)

    monkeypatch.setattr(command_module, "report_version", fake)


def _raise(exc: Exception) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise exc

    return httpx2.MockTransport(handler)


@pytest.mark.parametrize(
    "exc",
    [httpx2.ConnectError("boom"), ValueError("boom")],
)
def test_report_failure_after_files_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exc: Exception) -> None:
    _patched_report(monkeypatch, _raise(exc))
    err = io.StringIO()
    with pytest.raises(CommandError) as info:
        call_command(
            "hc_tenant_setup",
            "--slug",
            "acme",
            "--base-domain",
            "example.org",
            "--relay-host",
            "relay.example.org",
            "--env-file",
            str(tmp_path / ".env"),
            "--out",
            str(tmp_path / "hc_tenant"),
            "--token",
            TOKEN,
            "--registry-url",
            "https://gw.example.org",
            stdout=io.StringIO(),
            stderr=err,
        )
    message = str(info.value)
    assert f"registry report failed: {type(exc).__name__}" in message
    assert "are in place" in message
    assert TOKEN not in message + err.getvalue()
    assert (tmp_path / ".env").exists()
    assert (tmp_path / "hc_tenant" / "frpc.toml").exists()


def test_registry_refusal_is_nonzero_after_files_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patched_report(monkeypatch, httpx2.MockTransport(lambda r: httpx2.Response(401)))
    with pytest.raises(CommandError) as info:
        call_command(
            "hc_tenant_setup",
            "--slug",
            "acme",
            "--base-domain",
            "example.org",
            "--relay-host",
            "relay.example.org",
            "--env-file",
            str(tmp_path / ".env"),
            "--out",
            str(tmp_path / "hc_tenant"),
            "--token",
            TOKEN,
            "--registry-url",
            "https://gw.example.org",
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
    assert "HTTP 401" in str(info.value)
    assert TOKEN not in str(info.value)
    assert (tmp_path / "hc_tenant" / "frpc.toml").exists()


def test_directory_in_place_of_frpc_is_a_clean_command_error(tmp_path: Path) -> None:
    (tmp_path / "hc_tenant" / "frpc.toml").mkdir(parents=True)
    with pytest.raises(CommandError) as info:
        _run(tmp_path)
    message = str(info.value)
    assert message.startswith("could not read ")
    assert str(tmp_path / "hc_tenant" / "frpc.toml") in message
    assert TOKEN not in message
    assert not (tmp_path / ".env").exists()  # refused before the env write


def _allowed_line(tmp_path: Path) -> str:
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    return next(line for line in text.splitlines() if line.startswith("DJANGO_ALLOWED_HOSTS="))


def test_vhost_same_as_base_gives_no_duplicate(tmp_path: Path) -> None:
    _run(tmp_path)
    assert _allowed_line(tmp_path) == "DJANGO_ALLOWED_HOSTS=acme.example.org,127.0.0.1,localhost"


def test_vhost_different_lists_both_and_csrf_stays_public(tmp_path: Path) -> None:
    _run(tmp_path, "--vhost-domain", "vhost.example.net")
    assert _allowed_line(tmp_path) == (
        "DJANGO_ALLOWED_HOSTS=acme.example.org,acme.vhost.example.net,127.0.0.1,localhost"
    )
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "DJANGO_CSRF_TRUSTED_ORIGINS=https://acme.example.org\n" in env_text


@pytest.mark.parametrize("vhost", ["bad domain", "Example.net", "example", "vhost.example.net#x", "1.2.3.4"])
def test_invalid_vhost_refused(tmp_path: Path, vhost: str) -> None:
    with pytest.raises(CommandError) as info:
        _run(tmp_path, "--vhost-domain", vhost)
    assert TOKEN not in str(info.value)
    assert not (tmp_path / ".env").exists()
    assert not (tmp_path / "hc_tenant").exists()


def test_vhost_run_twice_is_idempotent(tmp_path: Path) -> None:
    _run(tmp_path, "--vhost-domain", "vhost.example.net")
    first = (tmp_path / ".env").read_text(encoding="utf-8")
    _run(tmp_path, "--vhost-domain", "vhost.example.net")
    assert (tmp_path / ".env").read_text(encoding="utf-8") == first
    assert first.count("# BEGIN hc_tenant_setup") == 1


def _env_block(tmp_path: Path) -> list[str]:
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    begin = text.index("# BEGIN hc_tenant_setup")
    end = text.index("# END hc_tenant_setup")
    return text[begin:end].splitlines()


def test_env_block_has_four_keys_with_registry_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(command_module, "report_version", lambda *args, **kwargs: 204)
    stdout, stderr = _run(tmp_path, "--registry-url", "https://gw.example.org")
    block = _env_block(tmp_path)
    assert "HC_REPORT_VERSION_ON_START=1" in block
    assert "HC_REGISTRY_URL=https://gw.example.org" in block
    assert "HC_TENANT_SLUG=acme" in block
    assert f"HC_TENANT_TOKEN={TOKEN}" in block
    assert TOKEN not in stdout + stderr


def test_env_block_omits_registry_keys_without_registry_url(tmp_path: Path) -> None:
    stdout, stderr = _run(tmp_path)
    block = _env_block(tmp_path)
    assert not any(line.startswith("HC_REGISTRY_URL=") for line in block)
    assert not any(line.startswith("HC_REPORT_VERSION_ON_START=") for line in block)
    assert not any(line.startswith("HC_TENANT_SLUG=") for line in block)
    assert TOKEN not in stdout + stderr


@pytest.mark.parametrize("key", ["HC_REPORT_VERSION_ON_START", "HC_REGISTRY_URL", "HC_TENANT_SLUG", "HC_TENANT_TOKEN"])
def test_key_outside_block_refuses_all_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    monkeypatch.setattr(command_module, "report_version", _no_registry)
    env_original = f"DJANGO_DEBUG=0\n{key}=old-value\n"
    (tmp_path / ".env").write_text(env_original, encoding="utf-8")
    with pytest.raises(CommandError) as refused:
        _run(tmp_path, "--registry-url", "https://gw.example.org")
    message = str(refused.value)
    assert key in message
    assert "Remove them from .env or delete the old lines, then run again" in message
    assert TOKEN not in message
    assert "old-value" not in message
    assert (tmp_path / ".env").read_text(encoding="utf-8") == env_original
    assert not (tmp_path / "hc_tenant" / "frpc.toml").exists()


def test_block_has_mcp_allowed_hosts_for_the_tenant_host(tmp_path: Path) -> None:
    _run(tmp_path)
    assert "MCP_ALLOWED_HOSTS=acme.example.org,localhost:*,127.0.0.1:*" in _env_block(tmp_path)


def test_block_has_mcp_allowed_hosts_on_the_vhost_domain(tmp_path: Path) -> None:
    _run(tmp_path, "--vhost-domain", "vhost.example.net")
    block = _env_block(tmp_path)
    assert "MCP_ALLOWED_HOSTS=acme.vhost.example.net,localhost:*,127.0.0.1:*" in block
    assert not any(line.startswith("MCP_ALLOWED_HOSTS=acme.example.org") for line in block)


def test_block_does_not_enable_mcp(tmp_path: Path) -> None:
    _run(tmp_path)
    assert not any(
        line.startswith("MCP_ENABLED") for line in (tmp_path / ".env").read_text(encoding="utf-8").splitlines()
    )


def test_rerun_keeps_mcp_allowed_hosts_single(tmp_path: Path) -> None:
    _run(tmp_path)
    _run(tmp_path)
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert text.count("MCP_ALLOWED_HOSTS=") == 1


def test_mcp_allowed_hosts_outside_block_is_refused(tmp_path: Path) -> None:
    env_original = "DJANGO_DEBUG=0\nMCP_ALLOWED_HOSTS=old-host.example\n"
    (tmp_path / ".env").write_text(env_original, encoding="utf-8")
    with pytest.raises(CommandError) as refused:
        _run(tmp_path)
    message = str(refused.value)
    assert "MCP_ALLOWED_HOSTS" in message
    assert "old-host.example" not in message
    assert TOKEN not in message
    assert (tmp_path / ".env").read_text(encoding="utf-8") == env_original
    assert not (tmp_path / "hc_tenant" / "frpc.toml").exists()
