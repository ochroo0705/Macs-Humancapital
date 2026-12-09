"""Set up one tenant's MACS Human Capital backend on this machine.

Writes a managed block into the .env file (allowed hosts, CSRF origin, trusted proxy header), renders
frpc.toml from deploy/frp/frpc.template.toml, prints the Windows service lines (never runs them) and,
when --registry-url is given, reports the versions to the gateway. Running it twice changes nothing.
The token is never printed. It is written only into the rendered frpc.toml.
"""

import contextlib
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from api.meta import API_VERSION
from api.tenant_setup import (
    MCP_ENV_KEYS,
    REPORT_ENV_KEYS,
    keys_outside_block,
    mcp_allowed_hosts,
    merge_env,
    registry_endpoint,
    render_frpc,
    report_env_values,
    report_version,
    service_install_lines,
    validate_backend_version,
    validate_hostname,
    validate_port,
    validate_slug,
)

TOKEN_ENV_VAR = "HC_TENANT_TOKEN"  # noqa: S105 (the name of an environment variable, not a secret)
DEFAULT_FRPC_EXE = r"C:\hc\frpc.exe"
SECRET_FILE_MODE = 0o600
TUNNEL_NOTE = "frpc.toml holds the tunnel secret: restrict its folder to the service account (Windows: icacls)"
ENV_COPY_NOTE = (
    "The .env block also holds this tenant's token (HC_TENANT_TOKEN), a second copy of the tunnel secret: "
    ".env must stay git-ignored (it is in .gitignore)."
)


def _read_text(path: Path) -> str:
    # newline="" keeps the file's own line endings (CRLF stays CRLF).
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _read_existing(path: Path) -> str:
    try:
        return _read_text(path)
    except OSError as exc:
        raise CommandError(f"could not read {path}: {type(exc).__name__}") from None


def _write_atomic(path: Path, text: str, *, mode: int | None = None) -> None:
    """Write through a temp file in the same folder, then swap it in with os.replace.

    On any failure the temp file is removed and the original file is left as it was.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp_name, mode)  # honoured on POSIX; on Windows only the read-only flag changes
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _clean(label: str, check: Callable[[], Any]) -> Any:
    """Run a validator; a ValueError becomes a CommandError that names the option, never the value."""
    try:
        return check()
    except ValueError as exc:
        raise CommandError(f"{label}: {exc}") from None


class Command(BaseCommand):
    help = (
        "Set up one tenant: write the .env block, render frpc.toml, print the Windows service lines and "
        "optionally report the versions to the gateway. Idempotent. --token is shown in shell history, "
        f"so prefer the {TOKEN_ENV_VAR} environment variable."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--slug", required=True, help="Tenant slug, e.g. acme (a-z, 0-9, inner hyphens, max 32).")
        parser.add_argument(
            "--base-domain",
            required=True,
            help="Domain the tenant is served on, lowercase, e.g. macs-hr.example.org.",
        )
        parser.add_argument(
            "--vhost-domain",
            default=None,
            help="Domain the gateway sends as Host, when it differs from --base-domain (default: the same).",
        )
        parser.add_argument("--relay-host", required=True, help="Host name or IPv4 address of the frps relay.")
        parser.add_argument("--relay-port", default=7000, help="frps bindPort, 1 to 65535 (default 7000).")
        parser.add_argument(
            "--local-port", default=8000, help="Local port of this Django app, 1 to 65535 (default 8000)."
        )
        parser.add_argument("--token", default=None, help=f"Tenant token. Otherwise the {TOKEN_ENV_VAR} variable.")
        parser.add_argument("--env-file", default=None, help="Env file to update (default: the repo's .env).")
        parser.add_argument("--out", default=None, help="Directory for the rendered frpc.toml (default app/hc_tenant).")
        parser.add_argument(
            "--frpc-exe", default=DEFAULT_FRPC_EXE, help=f"Path of frpc.exe (default {DEFAULT_FRPC_EXE})."
        )
        parser.add_argument("--registry-url", default=None, help="Gateway base URL; when given, report the versions.")
        parser.add_argument("--dry-run", action="store_true", help="Show what would happen; write and send nothing.")

    def handle(self, *args: Any, **options: Any) -> None:
        slug = _clean("--slug", lambda: validate_slug(options["slug"]))
        base_domain = _clean("--base-domain", lambda: validate_hostname(options["base_domain"], require_dot=True))
        vhost_domain = _clean(
            "--vhost-domain", lambda: validate_hostname(options["vhost_domain"] or base_domain, require_dot=True)
        )
        relay_host = _clean("--relay-host", lambda: validate_hostname(options["relay_host"], allow_ip=True))
        relay_port = _clean("--relay-port", lambda: validate_port(options["relay_port"]))
        local_port = _clean("--local-port", lambda: validate_port(options["local_port"]))
        token = options["token"] or os.environ.get(TOKEN_ENV_VAR, "")
        if not token:
            raise CommandError(f"no token: pass --token or set the {TOKEN_ENV_VAR} environment variable")

        repo_root = Path(settings.BASE_DIR).parent
        env_path = Path(options["env_file"]) if options["env_file"] else repo_root / ".env"
        out_dir = Path(options["out"]) if options["out"] else Path(settings.BASE_DIR) / "hc_tenant"
        frpc_path = out_dir / "frpc.toml"
        template_path = repo_root / "deploy" / "frp" / "frpc.template.toml"
        host = f"{slug}.{base_domain}"

        # The gateway sends Host with the vhost domain, so Django must accept that name too.
        hosts = [host] if vhost_domain == base_domain else [host, f"{slug}.{vhost_domain}"]
        env_values = {
            "DJANGO_ALLOWED_HOSTS": ",".join([*hosts, "127.0.0.1", "localhost"]),
            "DJANGO_CSRF_TRUSTED_ORIGINS": f"https://{host}",
            "AUDIT_TRUSTED_PROXY_HEADER": "HTTP_X_HC_CLIENT_IP",
            "SECURE_PROXY_SSL_HEADER_NAME": "HTTP_X_HC_FORWARDED_PROTO",
            "MCP_ALLOWED_HOSTS": mcp_allowed_hosts(slug, vhost_domain),
        }
        registry_url = options["registry_url"]
        backend_version = str(getattr(settings, "HC_BACKEND_VERSION", "unknown"))
        try:
            frpc_text = render_frpc(
                _read_text(template_path),
                slug=slug,
                token=token,
                server_addr=relay_host,
                server_port=relay_port,
                local_port=local_port,
            )
            env_values.update(report_env_values(slug=slug, token=token, registry_url=registry_url or None))
            existing = _read_existing(env_path) if env_path.exists() else ""
            guarded = (*MCP_ENV_KEYS, *(REPORT_ENV_KEYS if registry_url else ()))
            clashes = keys_outside_block(existing, guarded)
            if clashes:
                raise CommandError(
                    f"these keys are already set in {env_path} outside the managed block: "
                    f"{', '.join(clashes)}. Remove them from .env or delete the old lines, then run again. "
                    "Nothing was written."
                )
            env_text, warnings = merge_env(existing, env_values)
            service_lines = service_install_lines(options["frpc_exe"], str(frpc_path), slug)
            if registry_url:
                registry_endpoint(registry_url)
                validate_backend_version(backend_version)
        except ValueError as exc:
            raise CommandError(str(exc)) from None

        dry_run = options["dry_run"]
        env_status = "unchanged" if env_text == existing else "changed"
        frpc_status = "unchanged" if frpc_path.exists() and _read_existing(frpc_path) == frpc_text else "changed"

        if dry_run:
            self.stdout.write("DRY RUN: nothing is written and nothing is sent.")
            self.stdout.write(f"Would update the env block in {env_path} ({env_status}).")
            self.stdout.write(f"Would write {frpc_path} ({frpc_status}).")
        else:
            if env_status == "changed":
                self._store(env_path, env_text)
            if frpc_status == "changed":
                self._store_secret(out_dir, frpc_path, frpc_text)
            self.stdout.write(f"Env block in {env_path}: {env_status}.")
            self.stdout.write(f"frpc config at {frpc_path}: {frpc_status}.")
        if registry_url:
            self.stdout.write(ENV_COPY_NOTE)
        self.stdout.write(TUNNEL_NOTE)

        for warning in warnings:
            self.stderr.write(f"WARNING: {warning}")

        self.stdout.write("")
        self.stdout.write("Windows service lines (printed only, not run; run them in an Administrator shell):")
        for line in service_lines:
            self.stdout.write(f"  {line}")

        report_failure: str | None = None
        if registry_url:
            if dry_run:
                self.stdout.write(f"Would report the versions to {registry_endpoint(registry_url)} (not sent).")
            else:
                report_failure = self._report(registry_url, slug, token, backend_version)

        self.stdout.write("")
        self.stdout.write(
            f"Reminder: {frpc_path} holds this tenant's token. Never commit it. "
            "The hc_tenant/ folder is in .gitignore; check any other --out folder."
        )
        if report_failure is not None:
            raise CommandError(
                f"{report_failure}. The local files were written already and are in place; "
                "run the same command again to retry the report."
            )

    def _store(self, path: Path, text: str) -> None:
        try:
            _write_atomic(path, text)
        except OSError as exc:
            raise CommandError(f"could not write {path}: {type(exc).__name__}") from None

    def _store_secret(self, out_dir: Path, path: Path, text: str) -> None:
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_atomic(path, text, mode=SECRET_FILE_MODE)
        except OSError as exc:
            raise CommandError(f"could not write {path}: {type(exc).__name__}") from None

    def _report(self, registry_url: str, slug: str, token: str, backend_version: str) -> str | None:
        """Report the versions. Return an error line on failure, or None on success.

        Only the exception class name is used: its text could carry request details.
        """
        try:
            status = report_version(registry_url, slug, token, backend_version, API_VERSION)
        except Exception as exc:
            return f"registry report failed: {type(exc).__name__}"
        if status == 204:
            self.stdout.write("Version report accepted by the gateway.")
            return None
        return f"registry report failed: the gateway answered HTTP {status}"
