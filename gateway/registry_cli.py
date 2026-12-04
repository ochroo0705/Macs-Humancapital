"""Command line tool for the tenant registry.

Usage (from the repo root):

    python -m gateway.registry_cli add ACME --name "Acme LLC" --contact ops@acme.example
    python -m gateway.registry_cli disable ACME
    python -m gateway.registry_cli enable ACME
    python -m gateway.registry_cli list
    python -m gateway.registry_cli set-version ACME 2026.12.1 3

The registry file is --db PATH, else the GATEWAY_REGISTRY environment variable,
else gateway/registry.sqlite3 next to this file.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from gateway.registry import Registry

DEFAULT_DB = Path(__file__).resolve().parent / "registry.sqlite3"


def _default_db() -> str:
    return os.environ.get("GATEWAY_REGISTRY") or str(DEFAULT_DB)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m gateway.registry_cli", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--db", default=None, help="registry file (default: $GATEWAY_REGISTRY or gateway/registry.sqlite3)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="register a tenant and print its token once")
    add.add_argument("slug")
    add.add_argument("--name", required=True)
    add.add_argument("--contact", required=True)

    for name, help_text in (("disable", "stop a tenant from reporting"), ("enable", "allow a tenant to report again")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("slug")

    sub.add_parser("list", help="list all tenants (no tokens)")

    set_version = sub.add_parser("set-version", help="record a tenant's backend and API versions")
    set_version.add_argument("slug")
    set_version.add_argument("backend_version")
    set_version.add_argument("api_version", type=int)
    return parser


def run(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry = Registry(args.db or _default_db())
    try:
        if args.command == "add":
            token = registry.add(args.slug, args.name, args.contact)
            print(f"Added tenant {args.slug}.")
            print(f"Token (shown once, store it now): {token}")
        elif args.command == "disable":
            registry.set_status(args.slug, "disabled")
            print(f"Tenant {args.slug} disabled.")
        elif args.command == "enable":
            registry.set_status(args.slug, "active")
            print(f"Tenant {args.slug} enabled.")
        elif args.command == "list":
            tenants = registry.list()
            if not tenants:
                print("No tenants registered.")
            for t in tenants:
                print(
                    f"{t.slug}\t{t.status}\t{t.name}\tbackend={t.backend_version or '-'}"
                    f"\tapi={t.api_version}\tlast_seen={t.last_seen or '-'}\tcontact={t.contact}"
                )
        elif args.command == "set-version":
            registry.set_version(args.slug, args.backend_version, args.api_version)
            print(f"Tenant {args.slug}: backend {args.backend_version}, API {args.api_version}.")
    except (ValueError, KeyError) as exc:
        message = exc.args[0] if exc.args else str(exc)
        print(f"error: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
