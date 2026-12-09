"""Gateway entry point. Reads the GATEWAY_* variables and serves HTTP, or HTTPS when a certificate is set.

TLS: set GATEWAY_TLS_CERT and GATEWAY_TLS_KEY together (paths to PEM files), or neither. In production the gateway
terminates HTTPS itself. GATEWAY_HOST defaults to 127.0.0.1, so it must be set to the public address (for example
0.0.0.0) when TLS is used on a public port, or outside visitors cannot reach it. If a reverse proxy in front is used
instead, it needs its own decision about the visitor address (X-Forwarded-For) and the X-HC-Forwarded-Proto header;
this entry point does not handle those. Plain HTTP mode (no TLS variables) is for local tests only: forward.py always
sends X-HC-Forwarded-Proto: https, so a plain-HTTP deployment would tell the tenant every request was HTTPS.

GATEWAY_MODE=plugin serves the frps registry plugin (gateway/frp_plugin.py) instead of the public gateway, on
loopback only (GATEWAY_PLUGIN_HOST, default 127.0.0.1; any other host is refused; GATEWAY_PLUGIN_PORT, default 8091).
It reads GATEWAY_REGISTRY like the gateway. The default mode (unset or "gateway") is unchanged.

MCP limits (/api/mcp only, POST, GET and DELETE). Two buckets. Both answer 429
{"error": "rate limited"} with Retry-After, and a refused call is never forwarded:
- GATEWAY_MCP_PER_IP_PER_MINUTE (default 120) limits each client address (the TCP peer) per tenant. It is checked
  first, so a flooding client does not use up the tenant's bucket. The table holds at most 10 000 clients; when full,
  expired entries are dropped, and a new client that still does not fit gets 429.
- GATEWAY_MCP_PER_MINUTE (default 600) limits all of one tenant's /api/mcp calls together.
0 turns either limit off. An empty value means the default. A value that is not a whole number, or is negative,
stops the start.

MCP switch (/api/mcp, all methods). ENTITLEMENTS_URL (the AI proxy's base URL) and ENTITLEMENTS_TOKEN (the bearer
token the proxy expects) must be set together, or neither. Both set: a tenant the proxy does not allow for MCP gets
403 {"code": "mcp_not_in_plan"} and is never forwarded. Neither set: no enforcement. Only one set stops the start.
"""

from __future__ import annotations

import ipaddress
import logging
import os
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn

from gateway.app import create_app, quiet_client_loggers
from gateway.entitlements import ENTITLEMENTS_PATH, EntitlementCache, http_fetch
from gateway.frp_plugin import create_plugin_app
from gateway.ratelimit import FixedWindowLimiter
from gateway.registry import Registry

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RELAY_URL = "http://127.0.0.1:7080"
DEFAULT_BUILDS = "gateway/builds"
DEFAULT_MAX_BODY = 104857600
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = "8090"
DEFAULT_PLUGIN_HOST = "127.0.0.1"
DEFAULT_PLUGIN_PORT = "8091"
DEFAULT_MCP_PER_MINUTE = "600"
DEFAULT_MCP_PER_IP_PER_MINUTE = "120"
MCP_CLIENT_MAX_KEYS = 10_000
LOOPBACK_NAMES = ("localhost",)
# Hosts where ENTITLEMENTS_URL may be plain http (the test environment). urlsplit gives [::1] as '::1'.
PLAIN_HTTP_HOSTS = ("localhost", "127.0.0.1", "::1")


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is not set. Set it in the environment before starting the gateway.")
    return value


def _optional_path(env: Mapping[str, str], name: str) -> str:
    return env.get(name, "").strip()


def build_run_kwargs(env: Mapping[str, str]) -> dict[str, Any]:
    """Return the keyword arguments for uvicorn.run from the GATEWAY_HOST, GATEWAY_PORT and GATEWAY_TLS_* values.

    ssl_certfile and ssl_keyfile are added only when both GATEWAY_TLS_CERT and GATEWAY_TLS_KEY are set.
    The error messages name the variable but never print a path or file contents.
    """
    kwargs: dict[str, Any] = {
        "host": env.get("GATEWAY_HOST", DEFAULT_HOST),
        "port": int(env.get("GATEWAY_PORT", DEFAULT_PORT)),
        # proxy_headers=False: the gateway sets X-Forwarded-For itself from the TCP peer; uvicorn must not rewrite it.
        "proxy_headers": False,
        # access_log=False: uvicorn's access log writes the query string and client address for every request.
        # The gateway's own 'gateway' logger line is the only request log.
        "access_log": False,
    }
    cert = _optional_path(env, "GATEWAY_TLS_CERT")
    key = _optional_path(env, "GATEWAY_TLS_KEY")
    if not cert and not key:
        return kwargs
    if not cert:
        raise SystemExit("GATEWAY_TLS_CERT is not set. Set GATEWAY_TLS_CERT and GATEWAY_TLS_KEY together, or neither.")
    if not key:
        raise SystemExit("GATEWAY_TLS_KEY is not set. Set GATEWAY_TLS_CERT and GATEWAY_TLS_KEY together, or neither.")
    if not Path(cert).is_file():
        raise SystemExit("GATEWAY_TLS_CERT must point to an existing certificate file.")
    if not Path(key).is_file():
        raise SystemExit("GATEWAY_TLS_KEY must point to an existing key file.")
    kwargs["ssl_certfile"] = cert
    kwargs["ssl_keyfile"] = key
    return kwargs


def plugin_run_kwargs(env: Mapping[str, str]) -> dict[str, Any]:
    """Return the uvicorn.run keyword arguments for GATEWAY_MODE=plugin.

    The plugin is plain HTTP and must stay on loopback: frps is the only caller. A host that is not a loopback
    address is refused with SystemExit, and so is a port that is not a number from 1 to 65535.
    """
    host = env.get("GATEWAY_PLUGIN_HOST", DEFAULT_PLUGIN_HOST).strip() or DEFAULT_PLUGIN_HOST
    if host not in LOOPBACK_NAMES:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
        if not is_loopback:
            raise SystemExit(
                "GATEWAY_PLUGIN_HOST must be a loopback address (127.0.0.1 or ::1). The plugin is not public."
            )
    try:
        port = int(env.get("GATEWAY_PLUGIN_PORT", DEFAULT_PLUGIN_PORT))
    except ValueError:
        raise SystemExit("GATEWAY_PLUGIN_PORT must be a number from 1 to 65535.") from None
    if not 1 <= port <= 65535:
        raise SystemExit("GATEWAY_PLUGIN_PORT must be a number from 1 to 65535.")
    return {
        "host": host,
        "port": port,
        "proxy_headers": False,
        "access_log": False,
    }


def per_minute_setting(env: Mapping[str, str], name: str, default: str) -> int:
    """Return the variable ``name`` as a whole number, 0 or more (0 = off). An empty value means ``default``.

    A value that is not a whole number, or is negative, raises SystemExit that names the variable.
    """
    raw = env.get(name, "").strip() or default
    try:
        value = int(raw)
    except ValueError:
        value = -1
    if value < 0:
        raise SystemExit(f"{name} must be a whole number, 0 or more (0 turns the limit off).")
    return value


def mcp_per_minute(env: Mapping[str, str]) -> int:
    """GATEWAY_MCP_PER_MINUTE: all of one tenant's /api/mcp calls per minute (default 600, 0 = off)."""
    return per_minute_setting(env, "GATEWAY_MCP_PER_MINUTE", DEFAULT_MCP_PER_MINUTE)


def mcp_per_ip_per_minute(env: Mapping[str, str]) -> int:
    """GATEWAY_MCP_PER_IP_PER_MINUTE: one client's /api/mcp calls per tenant per minute (default 120, 0 = off)."""
    return per_minute_setting(env, "GATEWAY_MCP_PER_IP_PER_MINUTE", DEFAULT_MCP_PER_IP_PER_MINUTE)


def _require_secure_url(url: str) -> None:
    """ENTITLEMENTS_URL must be https. Plain http is allowed only for local test hosts (localhost, 127.0.0.1, [::1]).

    The token travels in this request, so a plain-http address to anywhere else is refused. The message names the
    variable and never the value.
    """
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        host = ""
    if host and parts.scheme == "https":
        return
    if host and parts.scheme == "http" and host in PLAIN_HTTP_HOSTS:
        return
    raise SystemExit(
        "ENTITLEMENTS_URL must be an https:// address. http:// is allowed only for localhost, 127.0.0.1 or [::1]."
    )


def entitlements_from_env(env: Mapping[str, str]) -> EntitlementCache | None:
    """The MCP switch from ENTITLEMENTS_URL (the AI proxy's base URL) and ENTITLEMENTS_TOKEN.

    Both empty = None (not enforced). Both set = a cache that fetches <URL>/v1/entitlements. Exactly one set stops
    the start, so a half-set config cannot leave MCP open. The messages name the variables, never their values.
    No network call happens here.
    """
    url = env.get("ENTITLEMENTS_URL", "").strip()
    token = env.get("ENTITLEMENTS_TOKEN", "").strip()
    if not url and not token:
        return None
    if not url:
        raise SystemExit(
            "ENTITLEMENTS_URL is not set. Set ENTITLEMENTS_URL and ENTITLEMENTS_TOKEN together, or neither."
        )
    if not token:
        raise SystemExit(
            "ENTITLEMENTS_TOKEN is not set. Set ENTITLEMENTS_URL and ENTITLEMENTS_TOKEN together, or neither."
        )
    _require_secure_url(url)
    endpoint = url.rstrip("/") + ENTITLEMENTS_PATH
    return EntitlementCache(fetch=partial(http_fetch, endpoint, token))


def main() -> None:
    """Read the GATEWAY_* variables and serve until stopped. GATEWAY_BASE_DOMAIN and GATEWAY_REGISTRY are required."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    quiet_client_loggers()  # httpx2 would log every upstream URL, with the apply token and query, at INFO
    mode = os.environ.get("GATEWAY_MODE", "").strip() or "gateway"
    if mode == "plugin":
        plugin_kwargs = plugin_run_kwargs(os.environ)
        uvicorn.run(create_plugin_app(Registry(_required("GATEWAY_REGISTRY"))), **plugin_kwargs)
        return
    if mode != "gateway":
        raise SystemExit("GATEWAY_MODE must be 'gateway' (default) or 'plugin'.")
    base_domain = _required("GATEWAY_BASE_DOMAIN")
    vhost_domain = os.environ.get("GATEWAY_VHOST_DOMAIN", "").strip() or base_domain
    relay_url = os.environ.get("GATEWAY_RELAY_URL", DEFAULT_RELAY_URL)
    registry_path = _required("GATEWAY_REGISTRY")
    # A relative GATEWAY_BUILDS is taken from the repo root, not from the current folder.
    builds_dir = REPO_ROOT / os.environ.get("GATEWAY_BUILDS", DEFAULT_BUILDS)
    max_body = int(os.environ.get("GATEWAY_MAX_BODY", DEFAULT_MAX_BODY))
    run_kwargs = build_run_kwargs(os.environ)
    mcp_limit = mcp_per_minute(os.environ)
    mcp_limiter = FixedWindowLimiter(mcp_limit) if mcp_limit > 0 else None
    client_limit = mcp_per_ip_per_minute(os.environ)
    mcp_client_limiter = FixedWindowLimiter(client_limit, max_keys=MCP_CLIENT_MAX_KEYS) if client_limit > 0 else None
    entitlements = entitlements_from_env(os.environ)

    app = create_app(
        Registry(registry_path),
        builds_dir,
        relay_url,
        vhost_domain,
        max_body,
        base_domain,
        mcp_limiter=mcp_limiter,
        mcp_client_limiter=mcp_client_limiter,
        entitlements=entitlements,
    )
    uvicorn.run(app, **run_kwargs)


if __name__ == "__main__":
    main()
