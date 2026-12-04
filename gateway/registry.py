"""Tenant registry for the MACS Human Capital gateway.

A small SQLite database that we own. It lists tenants (organisations that run
MACS Human Capital), their status, a hash of their access token, the versions
they last reported and when they were last seen. It holds no HR data.

Tokens are random. Only their SHA-256 hash is stored, so the database never
holds a usable token.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

SLUG_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$")
STATUSES = ("active", "disabled")

_SELECT_ONE = (
    "SELECT slug, name, status, token_hash, backend_version, api_version, last_seen, contact "
    "FROM tenants WHERE slug = ?"
)
_SELECT_ALL = (
    "SELECT slug, name, status, token_hash, backend_version, api_version, last_seen, contact FROM tenants ORDER BY slug"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    backend_version TEXT NOT NULL DEFAULT '',
    api_version INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT,
    contact TEXT NOT NULL DEFAULT ''
)
"""


@dataclass(frozen=True)
class Tenant:
    slug: str
    name: str
    status: Literal["active", "disabled"]
    token_hash: str
    backend_version: str
    api_version: int
    last_seen: str | None
    contact: str


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _check_slug(slug: str) -> None:
    if not SLUG_PATTERN.fullmatch(slug):
        raise ValueError(f"invalid tenant slug: {slug!r}")


def _check_status(status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"invalid status: {status!r} (expected one of {', '.join(STATUSES)})")


class Registry:
    """Tenant registry backed by one SQLite file.

    A new connection is opened for each call. The service is small, so this is
    simpler and safe across threads.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        with closing(self._connect()) as conn, conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def add(self, slug: str, name: str, contact: str) -> str:
        """Register a tenant. Returns its plain token. The token is not stored and cannot be shown again."""
        _check_slug(slug)
        token = secrets.token_urlsafe(32)
        try:
            with closing(self._connect()) as conn, conn:
                conn.execute(
                    "INSERT INTO tenants (slug, name, status, token_hash, contact) VALUES (?, ?, 'active', ?, ?)",
                    (slug, name, _hash_token(token), contact),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"tenant {slug!r} already exists") from exc
        return token

    def get(self, slug: str) -> Tenant | None:
        with closing(self._connect()) as conn:
            row = conn.execute(_SELECT_ONE, (slug,)).fetchone()
        return _to_tenant(row) if row else None

    def list(self) -> list[Tenant]:
        with closing(self._connect()) as conn:
            rows = conn.execute(_SELECT_ALL).fetchall()
        return [_to_tenant(row) for row in rows]

    def set_status(self, slug: str, status: str) -> None:
        _check_status(status)
        self._update(slug, "UPDATE tenants SET status = ? WHERE slug = ?", (status,))

    def set_version(self, slug: str, backend_version: str, api_version: int) -> None:
        self._update(
            slug,
            "UPDATE tenants SET backend_version = ?, api_version = ? WHERE slug = ?",
            (backend_version, api_version),
        )

    def touch(self, slug: str) -> None:
        self._update(slug, "UPDATE tenants SET last_seen = ? WHERE slug = ?", (_now(),))

    def verify_token(self, slug: str, token: str) -> bool:
        """True only when the slug exists, is active, and the token matches its stored hash."""
        tenant = self.get(slug)
        if tenant is None or tenant.status != "active":
            return False
        return hmac.compare_digest(_hash_token(token), tenant.token_hash)

    def _update(self, slug: str, sql: str, params: tuple[object, ...]) -> None:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(sql, (*params, slug))
            if cursor.rowcount == 0:
                raise KeyError(slug)


def _to_tenant(row: tuple) -> Tenant:
    slug, name, status, token_hash, backend_version, api_version, last_seen, contact = row
    return Tenant(
        slug=slug,
        name=name,
        status=status,
        token_hash=token_hash,
        backend_version=backend_version,
        api_version=api_version,
        last_seen=last_seen,
        contact=contact,
    )
