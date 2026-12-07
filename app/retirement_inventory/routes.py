"""Collects every Django URL route with its view, app and PORTED status."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.urls import URLPattern, URLResolver, get_resolver

from retirement_inventory.ported import is_ported, load_ported, sample_url

_EXCLUDED_PREFIXES = ("admin/", "api/")


@dataclass(frozen=True)
class RouteRow:
    pattern: str
    name: str | None
    view: str
    module: str
    app: str
    ported: bool


def _view_identity(callback: Any) -> tuple[str, str]:
    """Return (module, qualified name) for a view, using the class for class-based views."""
    view_class = getattr(callback, "view_class", None)
    target = view_class if view_class is not None else callback
    module = getattr(target, "__module__", None) or "<unknown>"
    qualname = getattr(target, "__qualname__", None) or getattr(target, "__name__", "<unknown>")
    return module, qualname


def _walk(
    patterns: list[Any],
    prefix: str,
    ported_patterns: list[Any],
    out: list[RouteRow],
) -> None:
    for entry in patterns:
        route = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            _walk(entry.url_patterns, route, ported_patterns, out)
            continue
        if not isinstance(entry, URLPattern):
            continue
        if route.startswith(_EXCLUDED_PREFIXES):
            continue
        module, qualname = _view_identity(entry.callback)
        out.append(
            RouteRow(
                pattern=route,
                name=entry.name,
                view=f"{module}.{qualname}",
                module=module,
                app=module.split(".", 1)[0],
                ported=is_ported(sample_url(route), ported_patterns),
            )
        )


def collect_routes() -> list[RouteRow]:
    """Walk the root URL resolver and return one row per route, excluding admin/ and api/."""
    rows: list[RouteRow] = []
    _walk(get_resolver().url_patterns, "", load_ported(), rows)
    return rows
