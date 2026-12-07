"""The workspace gate: who may open the workspace page, its tab strip and its export addresses.

Access is one gate, `can_use_workspace`: the role permission «Туслах ашиглах», the governed SQL switch on, the governed
database ready, and a non-empty catalogue for the viewer. This module is plain code with no view, so the API and the
MCP code can ask the gate without importing a Django view module (assistant.ws_views re-exports these names).
"""

from __future__ import annotations

import logging

from accounts.models import User
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from hr_sql.host import HrHost

from assistant import sqlanswer
from assistant.ws_limits import EXPORT_MAX_ROWS

logger = logging.getLogger(__name__)

GATE_CACHE_SECONDS = 60  # the gate answer per user is kept this long, shared by the views and the top bar
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
USE_PERMISSION = "assistant.use_assistant"  # «Туслах ашиглах», set per role on the role form

__all__ = [
    "EXPORT_MAX_ROWS",
    "GATE_CACHE_SECONDS",
    "USE_PERMISSION",
    "XLSX_TYPE",
    "can_use_workspace",
    "catalogue_views",
]


def catalogue_views(user: User) -> tuple:
    """The views the viewer may read. A module-level seam: the tests replace it, so no Firebird is needed."""
    return HrHost().catalogue_for(user).views


def _may_use(user: User) -> bool:
    """Whether the viewer's role carries «Туслах ашиглах». A module-level seam: most tests replace it (conftest.py)."""
    return user.has_perm(USE_PERMISSION)


def _gate(user: User) -> bool:
    """The gate itself: permission, switch on, governed database ready, at least one view. May raise (not caught)."""
    if not _may_use(user):
        return False
    if not sqlanswer._setting_enabled():
        return False
    if not sqlanswer._database_ready():
        return False
    return bool(catalogue_views(user))


def can_use_workspace(user: User | AnonymousUser) -> bool:
    """The workspace gate: «Туслах ашиглах» on the role, switch on, governed database ready, and at least one view.

    The answer per signed-in user is cached for GATE_CACHE_SECONDS (only the boolean; never an exception). An
    anonymous user answers False without touching the cache or the database.
    Fails closed: an error while the gate is worked out answers False (the views then 404, the nav shows no entry).
    Only the exception's type name is logged, never its message, which can carry a database detail.
    Switching governed SQL off, or revoking a view, may take up to 60 s to show on the page; every run and refine
    re-checks it live.
    """
    if not isinstance(user, User) or not user.is_authenticated:
        return False
    key = f"ws_gate:{user.pk}"
    try:
        cached = cache.get(key)
        if cached is not None:
            return bool(cached)
        allowed = _gate(user)
        cache.set(key, allowed, GATE_CACHE_SECONDS)
        return allowed
    except Exception as exc:
        logger.warning("workspace gate failed: %s", type(exc).__name__)
        return False
