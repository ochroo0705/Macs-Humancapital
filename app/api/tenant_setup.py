"""Pure helpers for the hc_tenant_setup command: the slug and host rules, frpc.toml rendering, the managed
block in the .env file, the Windows service lines (text only) and the version report to the gateway.

No Django here, so everything is unit-testable. The gateway's own slug and header rules live in
gateway/; this module repeats them on purpose and does not import from there.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Sequence
from urllib.parse import urlsplit, urlunsplit

import httpx2

BEGIN_MARKER = "# BEGIN hc_tenant_setup"
END_MARKER = "# END hc_tenant_setup"
REGISTRY_PATH = "/_registry/version"
REPORT_TIMEOUT_SECONDS = 5.0
MAX_API_VERSION = 1_000_000

_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOSTNAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
_NUMERIC_HOST = re.compile(r"[0-9.]+")
_PORT_TEXT = re.compile(r"[0-9]{1,5}")
_PLACEHOLDER = re.compile(r"\{\{([^{}\n]*)\}\}")
_ENV_KEY = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_BACKEND_VERSION = re.compile(r"[\x20-\x7e]{1,64}")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_MAX_HOSTNAME = 253


def validate_slug(slug: str) -> str:
    """Return the slug if it is 1 to 32 characters of a-z, 0-9 and inner hyphens; else ValueError."""
    if not _SLUG.fullmatch(slug):
        raise ValueError("slug must be 1 to 32 characters: a-z, 0-9 and hyphens, not at either end")
    return slug


def validate_hostname(value: str, *, allow_ip: bool = False, require_dot: bool = False) -> str:
    """Accept a host name of lowercase a-z, 0-9, dots and hyphens.

    Labels are 1 to 63 characters with no leading or trailing hyphen; the whole name is at most 253.
    Uppercase is refused, not folded. ``allow_ip`` also takes an IPv4 literal. ``require_dot`` needs at
    least two labels and a letter in the last one, which rules out IP addresses. The message never
    echoes the value.
    """
    if len(value) > _MAX_HOSTNAME:
        raise ValueError("host name is longer than 253 characters")
    if _NUMERIC_HOST.fullmatch(value):
        if allow_ip and _is_ipv4(value):
            return value
        raise ValueError("host name is not valid (an IP address is allowed only where stated)")
    if not _HOSTNAME.fullmatch(value):
        raise ValueError("host name may use only lowercase a-z, 0-9, dots and hyphens; labels 1 to 63 characters")
    if require_dot:
        labels = value.split(".")
        if len(labels) < 2 or not any(ch.isalpha() for ch in labels[-1]):
            raise ValueError("host name must be a domain such as example.org")
    return value


def _is_ipv4(value: str) -> bool:
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True


def validate_port(value: object) -> int:
    """A TCP port: an int, or digits as text, from 1 to 65535. Booleans and other types are refused."""
    if isinstance(value, bool):
        raise ValueError("port must be a whole number from 1 to 65535")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and _PORT_TEXT.fullmatch(value):
        number = int(value)
    else:
        raise ValueError("port must be a whole number from 1 to 65535")
    if not 1 <= number <= 65535:
        raise ValueError("port must be a whole number from 1 to 65535")
    return number


def _check_frpc_value(name: str, value: str) -> None:
    # The message names the field, never the value, so a secret cannot leak through an error.
    if not value:
        raise ValueError(f"{name} is empty")
    if any(ch in value for ch in '"\\') or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError(f"{name} contains a character that is not allowed in frpc.toml")


def _port_text(name: str, port: object) -> str:
    try:
        return str(validate_port(port))
    except ValueError:
        raise ValueError(f"{name} must be a port number from 1 to 65535") from None


def render_frpc(template: str, *, slug: str, token: str, server_addr: str, server_port: int, local_port: int) -> str:
    """Fill the five placeholders of deploy/frp/frpc.template.toml in one pass.

    A placeholder the template does not know is an error. Values are never re-scanned, so a value
    that happens to contain braces is copied as it is.
    """
    validate_slug(slug)
    _check_frpc_value("token", token)
    _check_frpc_value("server_addr", server_addr)
    values = {
        "SERVER_ADDR": server_addr,
        "SERVER_PORT": _port_text("server_port", server_port),
        "TOKEN": token,
        "SLUG": slug,
        "LOCAL_PORT": _port_text("local_port", local_port),
    }

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise ValueError(f"the template has an unknown placeholder named {name!r}")
        return values[name]

    return _PLACEHOLDER.sub(substitute, template)


def merge_env(existing: str, values: dict[str, str]) -> tuple[str, list[str]]:
    """Write ``values`` into one managed block of an .env text; return (new_text, warnings).

    The block runs from ``# BEGIN hc_tenant_setup`` to ``# END hc_tenant_setup``. An existing block is
    replaced in place, so running this twice gives the same text. Lines outside the block are kept
    exactly. A key already set outside the block is left alone and reported in the warnings, and it is
    not added to the block. The file's line ending (CRLF or LF) is kept. A file with two blocks, or a
    BEGIN with no END, is refused with ValueError and nothing is changed; the file must be fixed by hand.
    """
    for key, value in values.items():
        if not _ENV_NAME.fullmatch(key):
            raise ValueError(f"{key!r} is not a valid environment variable name")
        if "\n" in value or "\r" in value:
            raise ValueError(f"the value of {key} contains a line break")

    eol = "\r\n" if "\r\n" in existing else "\n"
    lines = re.findall(r"[^\n]*\n|[^\n]+", existing)

    kept: list[str] = []
    block_at: int | None = None
    in_block = False
    for line in lines:
        bare = line.rstrip("\r\n").strip()
        if not in_block and bare == BEGIN_MARKER:
            if block_at is not None:
                raise ValueError(f"the env file has two {BEGIN_MARKER} blocks; keep one and retry")
            in_block = True
            block_at = len(kept)
            continue
        if in_block:
            if bare == END_MARKER:
                in_block = False
            continue
        kept.append(line)
    if in_block:
        raise ValueError(f"the env file has a {BEGIN_MARKER} line with no matching {END_MARKER} line")

    outside: dict[str, int] = {}
    for number, line in enumerate(kept, start=1):
        match = _ENV_KEY.match(line)
        if match and match.group(1) in values and match.group(1) not in outside:
            outside[match.group(1)] = number

    warnings = [
        f"{key} is already set outside the managed block (line {outside[key]}); left unchanged"
        for key in values
        if key in outside
    ]
    managed = [f"{key}={value}" for key, value in values.items() if key not in outside]
    block_text = "".join(f"{line}{eol}" for line in (BEGIN_MARKER, *managed, END_MARKER))

    if block_at is None:
        if kept and not kept[-1].endswith("\n"):
            kept[-1] += eol
        kept.append(block_text)
    else:
        kept.insert(block_at, block_text)
    return "".join(kept), warnings


def service_install_lines(frpc_exe: str, config_path: str, slug: str) -> list[str]:
    """Windows ``sc.exe`` lines that would install frpc as service ``hc-frpc-<slug>``.

    Returned as text only. Nothing here runs them. frpc is not a Windows service program by itself,
    so a service wrapper may be needed before ``start`` works.
    """
    validate_slug(slug)
    for name, path in (("frpc_exe", frpc_exe), ("config_path", config_path)):
        if not path or '"' in path or any(ord(ch) < 0x20 for ch in path):
            raise ValueError(f"{name} must be a plain Windows path without quotes")
    service = f"hc-frpc-{slug}"
    bin_path = f'\\"{frpc_exe}\\" -c \\"{config_path}\\"'
    return [
        f'sc.exe create {service} binPath= "{bin_path}" start= auto DisplayName= "MACS HC tunnel {slug}"',
        f"sc.exe start {service}",
    ]


def validate_backend_version(backend_version: str) -> str:
    """The gateway accepts 1 to 64 printable ASCII characters for the backend version."""
    if not _BACKEND_VERSION.fullmatch(backend_version):
        raise ValueError("backend version must be 1 to 64 printable ASCII characters")
    return backend_version


def registry_endpoint(registry_url: str) -> str:
    """The full ``/_registry/version`` URL, rebuilt from the parts that were checked.

    https only, except http to a local address. No userinfo, query, fragment, whitespace or backslash.
    The returned string is the one that gets posted, so the token goes only where the check looked.
    """
    raw = registry_url.strip()
    if any(ch.isspace() or ch == "\\" for ch in raw):
        raise ValueError("registry URL contains whitespace or a backslash")
    try:
        parts = urlsplit(raw)
        port_ok = parts.port is None or 1 <= parts.port <= 65535
    except ValueError:
        raise ValueError("registry URL is not a valid URL") from None
    host = parts.hostname or ""
    if not host or not port_ok or "@" in parts.netloc:
        raise ValueError("registry URL needs a host and no user name or password")
    secure = parts.scheme == "https" or (parts.scheme == "http" and host in _LOCAL_HOSTS)
    if not secure or parts.query or parts.fragment:
        raise ValueError("registry URL must be https:// (http:// only for localhost) with no query or fragment")
    path = parts.path.rstrip("/") + REGISTRY_PATH
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def report_version(
    registry_url: str,
    slug: str,
    token: str,
    backend_version: str,
    api_version: int,
    *,
    client: httpx2.Client | None = None,
) -> int:
    """POST this tenant's versions to the gateway registry; return the HTTP status code.

    Only headers are sent (no body). Redirects are not followed, with or without an injected client,
    so the token cannot be forwarded to another host. The token is never logged or put into an
    error message.
    """
    validate_slug(slug)
    _check_frpc_value("token", token)
    validate_backend_version(backend_version)
    if isinstance(api_version, bool) or not isinstance(api_version, int) or not 1 <= api_version <= MAX_API_VERSION:
        raise ValueError("API version must be an integer from 1 to 1000000")
    url = registry_endpoint(registry_url)
    headers = {
        "Authorization": f"Bearer {token}",
        "X-HC-Slug": slug,
        "X-HC-Backend-Version": backend_version,
        "X-HC-Api-Version": str(api_version),
    }
    if client is not None:
        response = client.post(url, headers=headers, timeout=REPORT_TIMEOUT_SECONDS, follow_redirects=False)
        return response.status_code
    with httpx2.Client(timeout=REPORT_TIMEOUT_SECONDS) as own:
        return own.post(url, headers=headers, follow_redirects=False).status_code


REPORT_ENV_KEYS: tuple[str, ...] = (
    "HC_REPORT_VERSION_ON_START",
    "HC_REGISTRY_URL",
    "HC_TENANT_SLUG",
    "HC_TENANT_TOKEN",
)


MCP_ENV_KEYS: tuple[str, ...] = ("MCP_ALLOWED_HOSTS",)
MCP_LOCAL_HOSTS = "localhost:*,127.0.0.1:*"


def mcp_allowed_hosts(slug: str, public_domain: str) -> str:
    """The MCP Host allow-list for one tenant: its public host, then the local dev hosts.

    The gateway sends the tenant's public host as Host, so that name must be listed. MCP_ENABLED is
    never written here: a tenant turns MCP on deliberately.
    """
    validate_slug(slug)
    return f"{slug}.{public_domain},{MCP_LOCAL_HOSTS}"


def keys_outside_block(existing: str, keys: Sequence[str]) -> list[str]:
    """The keys among ``keys`` that are already set in ``existing`` outside the managed block."""
    _, warnings = merge_env(existing, dict.fromkeys(keys, ""))
    return [key for key in keys if any(line.startswith(f"{key} is already set") for line in warnings)]


def report_env_values(*, slug: str, token: str, registry_url: str | None = None) -> dict[str, str]:
    """The env keys the start-up version report reads, for the managed .env block.

    Without a registry URL nothing is returned: the token never goes into .env. With one, all four
    keys go in together (enable flag, registry URL, slug, token). The token is refused if it holds
    whitespace or ``#``, since an unquoted .env value cannot carry those. The message never echoes the value.
    """
    if not registry_url:
        return {}
    validate_slug(slug)
    _check_frpc_value("token", token)
    if any(ch.isspace() or ch == "#" for ch in token):
        raise ValueError("token contains whitespace or '#', which an .env value cannot hold")
    return {
        "HC_REPORT_VERSION_ON_START": "1",
        "HC_REGISTRY_URL": registry_url.strip(),
        "HC_TENANT_SLUG": slug,
        "HC_TENANT_TOKEN": token,
    }
