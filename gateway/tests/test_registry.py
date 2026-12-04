from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from gateway.registry import Registry


@pytest.fixture
def registry(tmp_path: Path) -> Registry:
    return Registry(str(tmp_path / "registry.sqlite3"))


def test_add_returns_token_and_stores_hash_only(registry: Registry, tmp_path: Path) -> None:
    token = registry.add("acme", "Acme LLC", "ops@acme.example")

    assert isinstance(token, str)
    assert len(token) >= 40

    tenant = registry.get("acme")
    assert tenant is not None
    assert tenant.slug == "acme"
    assert tenant.name == "Acme LLC"
    assert tenant.status == "active"
    assert tenant.contact == "ops@acme.example"
    assert tenant.last_seen is None
    assert tenant.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert tenant.token_hash != token

    # The plain token must not appear anywhere in the database file.
    raw = (tmp_path / "registry.sqlite3").read_bytes()
    assert token.encode() not in raw

    assert registry.verify_token("acme", token) is True
    assert registry.verify_token("acme", token + "x") is False


@pytest.mark.parametrize(
    "bad_slug",
    [
        "Acme",  # uppercase
        "acme.corp",  # dot
        "-acme",  # leading hyphen
        "acme-",  # trailing hyphen
        "a" * 33,  # over the regex limit (1 + 30 + 1 = 32 chars max)
        "",  # empty
    ],
)
def test_slug_rejected_when_invalid(registry: Registry, bad_slug: str) -> None:
    with pytest.raises(ValueError):
        registry.add(bad_slug, "Name", "contact")
    assert registry.list() == []


def test_slug_accepted_at_regex_limit(registry: Registry) -> None:
    slug = "a" + "b" * 30 + "1"  # 32 chars: 1 + 30 + 1, the longest the regex allows
    registry.add(slug, "Name", "contact")
    assert registry.get(slug) is not None


def test_duplicate_slug_refused(registry: Registry) -> None:
    registry.add("acme", "Acme", "a@example")
    with pytest.raises(ValueError):
        registry.add("acme", "Other", "b@example")
    assert registry.get("acme").name == "Acme"


def test_disabled_tenant_verify_token_false(registry: Registry) -> None:
    token = registry.add("acme", "Acme", "a@example")
    assert registry.verify_token("acme", token) is True

    registry.set_status("acme", "disabled")
    assert registry.get("acme").status == "disabled"
    assert registry.verify_token("acme", token) is False

    registry.set_status("acme", "active")
    assert registry.verify_token("acme", token) is True


def test_verify_token_unknown_slug_false(registry: Registry) -> None:
    assert registry.verify_token("nobody", "anything") is False


def test_set_status_rejects_unknown_value(registry: Registry) -> None:
    registry.add("acme", "Acme", "a@example")
    with pytest.raises(ValueError):
        registry.set_status("acme", "paused")


def test_set_version_roundtrip(registry: Registry) -> None:
    registry.add("acme", "Acme", "a@example")
    registry.set_version("acme", "2026.12.1", 3)

    tenant = registry.get("acme")
    assert tenant.backend_version == "2026.12.1"
    assert tenant.api_version == 3


def test_touch_sets_last_seen(registry: Registry) -> None:
    registry.add("acme", "Acme", "a@example")
    registry.touch("acme")
    last_seen = registry.get("acme").last_seen
    assert last_seen is not None
    assert "T" in last_seen  # ISO 8601


def test_unknown_slug_raises_key_error(registry: Registry) -> None:
    with pytest.raises(KeyError):
        registry.set_version("nobody", "1", 1)
    with pytest.raises(KeyError):
        registry.touch("nobody")
    with pytest.raises(KeyError):
        registry.set_status("nobody", "disabled")


def test_list_returns_all_tenants_and_get_missing_is_none(registry: Registry) -> None:
    registry.add("acme", "Acme", "a@example")
    registry.add("beta", "Beta", "b@example")
    slugs = sorted(t.slug for t in registry.list())
    assert slugs == ["acme", "beta"]
    assert registry.get("missing") is None


def test_database_survives_reopen(tmp_path: Path) -> None:
    path = str(tmp_path / "registry.sqlite3")
    token = Registry(path).add("acme", "Acme", "a@example")
    reopened = Registry(path)
    assert reopened.verify_token("acme", token) is True
    with closing(sqlite3.connect(path)) as conn:
        names = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    assert "tenants" in names


@pytest.mark.parametrize("bad_slug", ["ACME", "a.b", "-x", "", "x" * 40])
def test_get_invalid_slug_returns_none_and_verify_false(registry: Registry, bad_slug: str) -> None:
    registry.add("acme", "Acme", "a@example")
    assert registry.get(bad_slug) is None
    assert registry.verify_token(bad_slug, "anything") is False


def test_acme_and_acme2_do_not_cross(registry: Registry) -> None:
    token_acme = registry.add("acme", "Acme", "a@example")
    token_acme2 = registry.add("acme2", "Acme two", "b@example")
    assert registry.get("acme").slug == "acme"
    assert registry.get("acme2").slug == "acme2"
    assert registry.verify_token("acme", token_acme) is True
    assert registry.verify_token("acme2", token_acme2) is True
    assert registry.verify_token("acme2", token_acme) is False
    assert registry.verify_token("acme", token_acme2) is False
    assert registry.get("acm") is None
