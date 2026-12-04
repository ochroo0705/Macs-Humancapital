"""Rights for the admin panel. Nothing is copied here: every check calls the model's registered ModelAdmin, so the
Django admin and the admin panel always agree. An unknown slug, or a model the user may not view, is a 404 (the
module is hidden); a model the user may view but not change is a 403."""

from typing import Any, Literal

from accounts.models import User
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Model
from django.http import Http404

from adminpanel.registry import SPECS, AdminSpec

NOT_FOUND_MESSAGE = "Хуудас олдсонгүй"
# A user or role change that would give or take away more than the acting user holds (users and roles services).
ESCALATION_MESSAGE = "Зөвхөн супер админ энэ эрхийг өөрчилж эсвэл олгож чадна."

Action = Literal["module", "view", "add", "change", "delete"]


class _RightsRequest:
    """The minimal request object the ModelAdmin rights methods read: they only look at `request.user`."""

    def __init__(self, user: User) -> None:
        self.user = user


def can(user: User, model: type[Model], action: Action, obj: Model | None = None) -> bool:
    """True when the model's registered ModelAdmin allows `action` for `user`. The Django admin site's own gate comes
    first (the user is active and `is_staff`, as `AdminSite.has_permission` checks), so the panel is never more open
    than the Django admin. Models without a registered ModelAdmin are never allowed."""
    if not (user.is_active and user.is_staff):
        return False
    model_admin: Any = admin.site._registry.get(model)
    if model_admin is None:
        return False
    request = _RightsRequest(user)
    if action == "module":
        return bool(model_admin.has_module_permission(request))
    if action == "add":
        return bool(model_admin.has_add_permission(request))
    return bool(getattr(model_admin, f"has_{action}_permission")(request, obj))


def spec_for(user: User, slug: str, action: Action) -> AdminSpec:
    """The spec for `slug`, if `user` may do `action` on it. Unknown slugs and hidden modules raise Http404; a visible
    model that `user` may not do `action` on raises PermissionDenied."""
    spec = SPECS.get(slug)
    if spec is None or not can(user, spec.model, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if action != "view" and not can(user, spec.model, action):
        raise PermissionDenied
    return spec
