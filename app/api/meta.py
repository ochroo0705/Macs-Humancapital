"""GET /api/v1/meta: what the SPA needs before login (company, modules, CSRF token) and who is signed in."""

from accounts import modules
from accounts.landing import landing_url
from accounts.models import User
from django.conf import settings
from django.http import HttpRequest
from django.middleware.csrf import get_token
from employees.models import CompanySettings
from employees.templatetags.hr import own_record
from ninja import Router, Schema

from api.company_logo import stored_logo

meta_router = Router(tags=["meta"])

# The API's shape version. Bump it when the API changes in a way a client must notice.
# The gateway serves a tenant the newest build whose hcMinApiVersion (web/package.json) is <= this number.
API_VERSION: int = 1


class CompanyOut(Schema):
    name: str
    logo_url: str | None


class UserOut(Schema):
    id: int
    username: str
    first_name: str  # the template's avatar letter: first_name, else username (base.html line 39)
    full_name: str
    must_change_password: bool
    perms: list[str]
    own_record: bool  # the user has an employee record of their own («Миний хуудас» in the nav)
    landing: str  # the page a sign-in lands on (accounts/landing.py), e.g. "/employees/today/"


class MetaOut(Schema):
    backend_version: str
    api_version: int
    company: CompanyOut
    modules: dict[str, bool]
    csrf: str
    user: UserOut | None
    welcome_enabled: bool  # the public welcome page and its demo-request form are on (PUBLIC_WELCOME)
    assistant_enabled: bool  # the help assistant is on for this signed-in user (false for anonymous callers)
    workspace_enabled: bool  # the assistant workspace gate is open for this signed-in user (false for anonymous)


def _company() -> dict[str, object]:
    # Read, never create: a site with no company row yet answers an empty name and no logo.
    row = CompanySettings.objects.filter(pk=1).first()
    if row is None:
        return {"name": "", "logo_url": None}
    # The logo is served by /api (company_logo), and only when that endpoint would serve it: `v` is its digest's start.
    logo = stored_logo()
    logo_url = None if logo is None else f"/api/v1/company/logo?v={logo.digest[:8]}"
    return {"name": row.name, "logo_url": logo_url}


def _user_out(user: User, request: HttpRequest) -> dict[str, object]:
    # Rights of a module that is switched off are dropped here: get_all_permissions() does not ask modules.
    perms = sorted(p for p in user.get_all_permissions() if not modules.blocked_perm(p))
    return {
        "id": user.pk,
        "username": user.get_username(),
        "first_name": user.first_name,
        "full_name": user.get_full_name(),
        "must_change_password": bool(getattr(user, "must_change_password", False)),
        "perms": perms,
        "own_record": bool(own_record({"request": request})),
        "landing": landing_url(user),
    }


def _assistant_enabled(user: User | None) -> bool:
    if user is None or not user.is_authenticated:
        return False
    from assistant.providers import is_enabled  # local import: the assistant app loads its models

    return is_enabled()


def _workspace_enabled(user: User | None) -> bool:
    if user is None or not user.is_authenticated:
        return False
    from assistant.ws_views import can_use_workspace  # local import: the assistant app loads its models

    return can_use_workspace(user)


@meta_router.get("", auth=None, response=MetaOut)  # anonymous on purpose: the SPA reads it before login
def meta(request: HttpRequest) -> dict[str, object]:
    user = getattr(request, "user", None)
    signed_in = user is not None and user.is_authenticated
    return {
        "backend_version": settings.HC_BACKEND_VERSION,
        "api_version": API_VERSION,
        "company": _company(),
        "modules": modules.state(),
        "csrf": get_token(request),
        "user": _user_out(user, request) if signed_in else None,
        "welcome_enabled": settings.PUBLIC_WELCOME,
        "assistant_enabled": _assistant_enabled(user if signed_in else None),
        "workspace_enabled": _workspace_enabled(user if signed_in else None),
    }
