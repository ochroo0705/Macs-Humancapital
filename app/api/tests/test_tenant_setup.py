"""Pure helpers of the hc_tenant_setup command (api/tenant_setup.py). No Django, no database."""

import tomllib
from pathlib import Path

import httpx2
import pytest

from api.tenant_setup import (
    merge_env,
    registry_endpoint,
    render_frpc,
    report_version,
    service_install_lines,
    validate_hostname,
    validate_port,
    validate_slug,
)

TEMPLATE = Path(__file__).resolve().parents[3] / "deploy" / "frp" / "frpc.template.toml"
TOKEN = "tok-9f3c1a7e5b2d4c60"  # noqa: S105 (fake test token)
BEGIN = "# BEGIN hc_tenant_setup"
END = "# END hc_tenant_setup"


def _render(**overrides: object) -> str:
    kwargs: dict[str, object] = {
        "slug": "acme",
        "token": TOKEN,
        "server_addr": "relay.example.org",
        "server_port": 7000,
        "local_port": 8000,
    }
    kwargs.update(overrides)
    return render_frpc(TEMPLATE.read_text(encoding="utf-8"), **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("slug", ["Acme", "a.b", "-acme", "acme-", "", "a" * 33, "acme_co", "acme\n"])
def test_validate_slug_rejects_bad(slug: str) -> None:
    with pytest.raises(ValueError):
        validate_slug(slug)


def test_validate_slug_accepts_edges() -> None:
    assert validate_slug("a") == "a"
    assert validate_slug("a" * 32) == "a" * 32
    assert validate_slug("acme-01") == "acme-01"


def test_render_frpc_replaces_all_placeholders_and_parses() -> None:
    text = _render()
    assert "{{" not in text
    data = tomllib.loads(text)
    assert data["serverAddr"] == "relay.example.org"
    assert data["serverPort"] == 7000
    assert data["user"] == "acme"
    assert data["metadatas"]["token"] == TOKEN
    proxy = data["proxies"][0]
    assert proxy["name"] == "acme"
    assert proxy["subdomain"] == "acme"
    assert proxy["localPort"] == 8000
    assert proxy["localIP"] == "127.0.0.1"


@pytest.mark.parametrize("bad", ['tok"en', "tok\\en", "tok\nen", "tok\ren", "tok\ten"])
def test_render_frpc_refuses_quote_in_token(bad: str) -> None:
    with pytest.raises(ValueError) as info:
        _render(token=bad)
    assert bad not in str(info.value)  # the message names the field, never echoes the value


def test_render_frpc_refuses_bad_server_addr_and_empty_token() -> None:
    with pytest.raises(ValueError):
        _render(server_addr='relay"x')
    with pytest.raises(ValueError):
        _render(token="")


def test_render_frpc_refuses_leftover_placeholder() -> None:
    with pytest.raises(ValueError):
        render_frpc("x = {{UNKNOWN}}\n", slug="acme", token=TOKEN, server_addr="h", server_port=7000, local_port=8000)


def test_merge_env_idempotent_and_preserves_outside() -> None:
    existing = "DJANGO_DEBUG=0\nSECRET=abc\n"
    values = {
        "DJANGO_ALLOWED_HOSTS": "acme.example.org,127.0.0.1,localhost",
        "AUDIT_TRUSTED_PROXY_HEADER": "HTTP_X_HC_CLIENT_IP",
        "SECURE_PROXY_SSL_HEADER_NAME": "HTTP_X_HC_FORWARDED_PROTO",
    }
    first, warnings1 = merge_env(existing, values)
    assert first.startswith("DJANGO_DEBUG=0\nSECRET=abc\n")
    assert first.count(BEGIN) == 1
    assert "DJANGO_ALLOWED_HOSTS=acme.example.org,127.0.0.1,localhost" in first
    assert warnings1 == []

    second, warnings2 = merge_env(first, values)
    assert second == first
    assert warnings2 == []

    changed, _ = merge_env(first, {"AUDIT_TRUSTED_PROXY_HEADER": "HTTP_X_REAL_IP"})
    assert changed.count(BEGIN) == 1
    assert changed.count(END) == 1
    assert "DJANGO_ALLOWED_HOSTS" not in changed
    assert "SECURE_PROXY_SSL_HEADER_NAME=HTTP_X_HC_FORWARDED_PROTO" in first
    assert "AUDIT_TRUSTED_PROXY_HEADER=HTTP_X_REAL_IP" in changed
    assert changed.startswith("DJANGO_DEBUG=0\nSECRET=abc\n")


def test_merge_env_reports_key_defined_outside_block() -> None:
    existing = "DJANGO_CSRF_TRUSTED_ORIGINS=https://other.example\n"
    new, warnings = merge_env(existing, {"DJANGO_CSRF_TRUSTED_ORIGINS": "https://acme.example.org"})
    assert "DJANGO_CSRF_TRUSTED_ORIGINS=https://other.example\n" in new
    assert "https://acme.example.org" not in new
    assert len(warnings) == 1
    assert "DJANGO_CSRF_TRUSTED_ORIGINS" in warnings[0]
    assert "https://other.example" not in warnings[0]


def test_merge_env_keeps_crlf() -> None:
    existing = "A=1\r\nB=2\r\n"
    new, warnings = merge_env(existing, {"K": "v"})
    assert new == f"A=1\r\nB=2\r\n{BEGIN}\r\nK=v\r\n{END}\r\n"
    assert warnings == []
    again, _ = merge_env(new, {"K": "v"})
    assert again == new


def test_merge_env_refuses_unterminated_block() -> None:
    with pytest.raises(ValueError):
        merge_env(f"A=1\n{BEGIN}\nK=v\n", {"K": "w"})


def test_service_install_lines_text_only(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("service lines must never be executed")

    monkeypatch.setattr("subprocess.run", no_run)
    monkeypatch.setattr("subprocess.Popen", no_run)
    lines = service_install_lines(r"C:\hc\frpc.exe", r"C:\Info HR\app\hc_tenant\frpc.toml", "acme")
    assert all(isinstance(line, str) for line in lines)
    assert any(line.startswith("sc.exe create hc-frpc-acme") for line in lines)
    assert any(line.startswith("sc.exe start hc-frpc-acme") for line in lines)
    joined = "\n".join(lines)
    assert r"C:\hc\frpc.exe" in joined
    assert r"C:\Info HR\app\hc_tenant\frpc.toml" in joined


def test_service_install_lines_refuses_bad_slug() -> None:
    with pytest.raises(ValueError):
        service_install_lines(r"C:\hc\frpc.exe", r"C:\x\frpc.toml", "Bad Slug")


def test_report_version_sends_headers_no_body_and_never_logs_token(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(204)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    status = report_version("https://gw.example.org/", "acme", TOKEN, "2026.12.1", 1, client=client)

    assert status == 204
    assert len(seen) == 1
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://gw.example.org/_registry/version"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.headers["x-hc-slug"] == "acme"
    assert request.headers["x-hc-backend-version"] == "2026.12.1"
    assert request.headers["x-hc-api-version"] == "1"
    assert request.read() == b""
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert TOKEN not in caplog.text


def test_report_version_returns_refusal_status() -> None:
    client = httpx2.Client(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(401, json={"error": "unauthorized"}))
    )
    assert report_version("https://gw.example.org", "acme", TOKEN, "1", 1, client=client) == 401


def test_report_version_refuses_plain_http_to_remote_host() -> None:
    with pytest.raises(ValueError):
        report_version("http://gw.example.org", "acme", TOKEN, "1", 1)


@pytest.mark.parametrize(
    "value",
    ["example.org", "macs-hr.example.org", "a.b", "x1.y2.example.org", "a" * 63 + ".org"],
)
def test_validate_hostname_accepts(value: str) -> None:
    assert validate_hostname(value, require_dot=True) == value


@pytest.mark.parametrize(
    "value",
    [
        "Example.org",  # uppercase is refused, not silently lowercased
        "exa mple.org",
        "example.org#x",
        'example."org',
        "example.org\n",
        "example,org",
        "-example.org",
        "example-.org",
        "exa_mple.org",
        "a" * 64 + ".org",
        "",
        "example",  # no dot, refused when require_dot is set
        "1.2.3.4",  # an IP literal is not a base domain
        ("a" * 63 + ".") * 4 + "org",  # over 253 characters
    ],
)
def test_validate_hostname_rejects_for_base_domain(value: str) -> None:
    with pytest.raises(ValueError):
        validate_hostname(value, require_dot=True)


def test_validate_hostname_relay_host_rules() -> None:
    assert validate_hostname("relay.example.org", allow_ip=True) == "relay.example.org"
    assert validate_hostname("10.0.0.5", allow_ip=True) == "10.0.0.5"
    for bad in ["relay host", 'relay"x', "relay#x", "relay,x", "-relay", "10.0.0.300"]:
        with pytest.raises(ValueError):
            validate_hostname(bad, allow_ip=True)


@pytest.mark.parametrize("value", [1, 7000, 65535, "1", "7000", "65535"])
def test_validate_port_accepts(value: object) -> None:
    assert validate_port(value) == int(str(value))


@pytest.mark.parametrize("value", [0, 65536, -1, "abc", "", "70000", "80 ", True, None, 1.5])
def test_validate_port_rejects(value: object) -> None:
    with pytest.raises(ValueError):
        validate_port(value)


def test_merge_env_no_trailing_newline() -> None:
    new, warnings = merge_env("A=1", {"K": "v"})
    assert new == f"A=1\n{BEGIN}\nK=v\n{END}\n"
    assert warnings == []


def test_merge_env_refuses_two_blocks() -> None:
    twice = f"{BEGIN}\nK=v\n{END}\nX=1\n{BEGIN}\nK=w\n{END}\n"
    with pytest.raises(ValueError):
        merge_env(twice, {"K": "v"})


def test_merge_env_block_and_outside_key_together() -> None:
    existing = f"KEEP=1\n{BEGIN}\nOLD=0\n{END}\nAUDIT_TRUSTED_PROXY_HEADER=HTTP_X_REAL_IP\n"
    new, warnings = merge_env(existing, {"OLD": "1", "AUDIT_TRUSTED_PROXY_HEADER": "HTTP_X_FORWARDED_FOR"})
    assert new.startswith("KEEP=1\n")
    assert "AUDIT_TRUSTED_PROXY_HEADER=HTTP_X_REAL_IP\n" in new
    assert "OLD=1" in new and "OLD=0" not in new
    assert "AUDIT_TRUSTED_PROXY_HEADER=HTTP_X_FORWARDED_FOR" not in new
    assert len(warnings) == 1


def test_registry_endpoint_returns_rebuilt_url() -> None:
    assert registry_endpoint("HTTPS://gw.example.org:8443/") == "https://gw.example.org:8443/_registry/version"


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pw@gw.example.org",
        "https://gw.example.org\\evil.example",
        "https://gw.example.org?x=1",
        "https://gw example.org",
    ],
)
def test_registry_endpoint_refuses_odd_urls(url: str) -> None:
    with pytest.raises(ValueError):
        registry_endpoint(url)


def test_report_version_does_not_follow_redirects_with_injected_client() -> None:
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        return httpx2.Response(302, headers={"Location": "https://other.example.net/_registry/version"})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    status = report_version("https://gw.example.org", "acme", TOKEN, "1", 1, client=client)
    assert status == 302
    assert seen == ["https://gw.example.org/_registry/version"]


FAKE_TOKEN = "tok-abc123"  # noqa: S105 (fake test token)
FAKE_SPACED = "tok with space"  # noqa: S105 (fake test token)


def test_report_env_values_registry_keys_only_with_registry_url() -> None:
    from api.tenant_setup import report_env_values

    assert report_env_values(slug="acme", token=FAKE_TOKEN) == {}
    full = report_env_values(slug="acme", token=FAKE_TOKEN, registry_url=" https://gw.example.org ")
    assert full["HC_REPORT_VERSION_ON_START"] == "1"
    assert full["HC_REGISTRY_URL"] == "https://gw.example.org"
    with pytest.raises(ValueError) as refused:
        report_env_values(slug="acme", token=FAKE_SPACED, registry_url="https://gw.example.org")
    assert FAKE_SPACED not in str(refused.value)


def test_mcp_allowed_hosts_value_is_tenant_host_plus_local() -> None:
    from api.tenant_setup import mcp_allowed_hosts

    assert mcp_allowed_hosts("acme", "example.org") == "acme.example.org,localhost:*,127.0.0.1:*"
