from accounts import auth_service
from accounts.auth_service import AuthError
from accounts.models import User
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from ninja.utils import check_csrf

from api.errors import ApiError

auth_router = Router(tags=["auth"])


class CsrfOut(Schema):
    token: str


class LoginIn(Schema):
    username: str
    password: str


class LoginOut(Schema):
    ok: bool
    must_change_password: bool
    csrf: str


@auth_router.get("/csrf", auth=None, response=CsrfOut)
def csrf_token(request: HttpRequest) -> dict[str, str]:
    return {"token": get_token(request)}


@auth_router.post("/login", auth=None, response=LoginOut)
def login_view(request: HttpRequest, payload: LoginIn) -> dict[str, object]:
    # ninja views are csrf_exempt, so the login form's token check is done here (same as cookie auth).
    if check_csrf(request):
        raise HttpError(403, "CSRF check Failed")
    try:
        user = auth_service.authenticate_user(request, payload.username, payload.password)
    except AuthError as exc:
        raise ApiError(400, exc.messages) from exc
    state = auth_service.start_session(request, user)
    # login() rotates the CSRF secret, so the token the page holds before login is stale: return the new one.
    return {"ok": True, "must_change_password": state.must_change_password, "csrf": get_token(request)}


@auth_router.post("/logout", auth=django_auth, response={204: None})
def logout_view(request: HttpRequest) -> HttpResponse:
    auth_service.end_session(request)
    return HttpResponse(status=204)


class PasswordIn(Schema):
    old_password: str = ""
    new_password1: str
    new_password2: str


@auth_router.post("/password", auth=django_auth, response={204: None})
def password_view(request: HttpRequest, payload: PasswordIn) -> HttpResponse:
    if check_csrf(request):
        raise HttpError(403, "CSRF check Failed")
    user = request.user
    assert isinstance(user, User)
    try:
        auth_service.change_password(
            request, user, payload.old_password, payload.new_password1, payload.new_password2
        )
    except AuthError as exc:
        raise ApiError(400, exc.messages, exc.field_errors) from exc
    return HttpResponse(status=204)
