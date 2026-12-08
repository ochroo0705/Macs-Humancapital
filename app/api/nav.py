"""GET /api/v1/nav: the top bar's menu groups for the signed-in user, the same list the server template draws."""

from urllib.parse import urlsplit

from accounts.nav import NavGroup, top_nav
from config.spa_match import match_spa_path
from django.http import HttpRequest
from employees.templatetags.hr import own_record
from leave.services.requests_nav import requests_nav
from ninja import Router, Schema
from ninja.security import django_auth

nav_router = Router(tags=["nav"])


class NavItemOut(Schema):
    label: str
    url: str
    active: bool
    badge: int
    icon: str
    hint: str
    compact: bool
    section: str


class NavGroupOut(Schema):
    key: str
    label: str
    active: bool
    badge: int
    items: list[NavItemOut]


def _match_path(request: HttpRequest, path: str) -> None:
    """Set the request's resolver match from the SPA path, so the existing `active` rules work unchanged. The match
    comes from config/spa_match.py (no Django resolver: the React pages have no Django route). A path that matches no
    React page leaves nothing active. The bare path is kept on the request too, for the pages the table does not name
    (such as /me/saved/). A malformed URL such as "//[" trusts no SPA path at all."""
    try:
        spa_path = urlsplit(path).path
    except ValueError:
        request.spa_path = ""  # type: ignore[attr-defined]
        request.resolver_match = None  # type: ignore[assignment]
        return
    request.spa_path = spa_path  # type: ignore[attr-defined]
    request.resolver_match = match_spa_path(spa_path)  # type: ignore[assignment]


def _group_out(group: NavGroup) -> dict[str, object]:
    return {
        "key": group.key,
        "label": group.label,
        "active": group.active,
        "badge": group.badge,
        "items": [
            {
                "label": item.label,
                "url": item.url,
                "active": item.active,
                "badge": item.badge,
                "icon": item.icon,
                "hint": item.hint,
                "compact": item.compact,
                "section": item.section,
            }
            for item in group.items
        ],
    }


@nav_router.get("", auth=django_auth, response=list[NavGroupOut])
def nav(request: HttpRequest, path: str = "") -> list[dict[str, object]]:
    _match_path(request, path)
    context = {"request": request}
    groups = top_nav(request, bool(own_record(context)), requests_nav(context))
    return [_group_out(group) for group in groups]
