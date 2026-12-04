"""Checks the frp config files under deploy/frp.

The frpc file is a template: `hc_tenant_setup` fills in the {{...}} placeholders.
These tests fill them with sample values and then parse the result as TOML, so a
broken template fails here instead of on a tenant's machine.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from gateway.pages import OFFLINE_MARKER

REPO_ROOT = Path(__file__).resolve().parents[2]
FRP_DIR = REPO_ROOT / "deploy" / "frp"
FRPS_PATH = FRP_DIR / "frps.toml"
FRPC_PATH = FRP_DIR / "frpc.template.toml"

PLACEHOLDER_NAMES = {"SERVER_ADDR", "SERVER_PORT", "TOKEN", "SLUG", "LOCAL_PORT"}
PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")

SAMPLES = {
    "SERVER_ADDR": "203.0.113.10",
    "SERVER_PORT": "7000",
    "TOKEN": "sample-token-for-tests",
    "SLUG": "acme",
    "LOCAL_PORT": "8000",
}


def _fill(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        assert name in SAMPLES, f"unknown placeholder {{{{{name}}}}}"
        return SAMPLES[name]

    return PLACEHOLDER_RE.sub(repl, text)


def test_frpc_template_has_every_placeholder_and_no_other() -> None:
    text = FRPC_PATH.read_text(encoding="utf-8")
    found = {m.group(1) for m in PLACEHOLDER_RE.finditer(text)}
    assert found == PLACEHOLDER_NAMES
    # Every "{{" must be a well-formed placeholder: no stray or malformed markers.
    assert text.count("{{") == len(list(PLACEHOLDER_RE.finditer(text)))


def test_frps_config_has_no_placeholders() -> None:
    text = FRPS_PATH.read_text(encoding="utf-8")
    assert "{{" not in text


def test_frps_config_parses_and_has_required_values() -> None:
    cfg = tomllib.loads(FRPS_PATH.read_text(encoding="utf-8"))
    assert cfg["bindPort"] == 7000
    # The registry plugin is the only login gate; no static token table may be active.
    assert "auth" not in cfg
    # frp default is 60 s; the gateway waits 300 s.
    assert cfg["vhostHTTPTimeout"] == 300
    assert cfg["vhostHTTPPort"] == 7080
    assert cfg["proxyBindAddr"] == "127.0.0.1"
    assert cfg["webServer"]["addr"] == "127.0.0.1"
    assert cfg["httpPlugins"][0]["name"] == "hc-registry"
    assert cfg["httpPlugins"][0]["addr"] == "127.0.0.1:8091"
    assert cfg["httpPlugins"][0]["path"] == "/frp-handler"
    # Ping too: a refused heartbeat closes a live tunnel of a disabled tenant (see gateway/frp_plugin.py).
    assert cfg["httpPlugins"][0]["ops"] == ["Login", "NewProxy", "Ping"]


def test_frpc_template_parses_after_filling_placeholders() -> None:
    cfg = tomllib.loads(_fill(FRPC_PATH.read_text(encoding="utf-8")))
    assert cfg["serverAddr"] == SAMPLES["SERVER_ADDR"]
    assert cfg["serverPort"] == int(SAMPLES["SERVER_PORT"])
    assert cfg["loginFailExit"] is False
    assert cfg["metadatas"]["token"] == SAMPLES["TOKEN"]
    assert cfg["user"] == SAMPLES["SLUG"]
    assert cfg["transport"]["heartbeatInterval"] > 0
    assert cfg["transport"]["heartbeatTimeout"] > cfg["transport"]["heartbeatInterval"]
    proxies = cfg["proxies"]
    assert len(proxies) == 1
    proxy = proxies[0]
    assert proxy["name"] == SAMPLES["SLUG"]
    assert proxy["type"] == "http"
    assert proxy["localIP"] == "127.0.0.1"
    assert proxy["localPort"] == int(SAMPLES["LOCAL_PORT"])
    assert proxy["subdomain"] == SAMPLES["SLUG"]


def test_frps_custom_404_page_is_offline_marker_file() -> None:
    cfg = tomllib.loads(FRPS_PATH.read_text(encoding="utf-8"))
    # frps answers 404 for an offline or unknown tenant. This page carries the marker the gateway looks for.
    # The path is relative to frps's working directory: these tests resolve it from the repo root.
    page_path = REPO_ROOT / cfg["custom404Page"]
    assert page_path.is_file()
    assert OFFLINE_MARKER in page_path.read_bytes()
