"""Version report from a tenant's backend to the gateway: ``POST /_registry/version``.

The backend calls this at the gateway's address with its tenant token, so the gateway learns which
backend and API version a tenant runs. The gateway never reads request bodies (spec 5.1), so the
versions travel in headers and the body, if any, is ignored:

- ``Authorization: Bearer <token>``
- ``X-HC-Slug``: the tenant slug
- ``X-HC-Backend-Version``: 1..64 printable ASCII characters
- ``X-HC-Api-Version``: a decimal integer from 1 to 1_000_000

Order: no slug or token, or a token that does not verify, gives the same 401 as every other failure.
Only after the token verifies are the version headers checked (400 ``bad_version``). Then the versions
are stored and ``last_seen`` is touched, and the answer is 204 with no body.
Nothing here logs the token or the version headers.
"""

from __future__ import annotations

import re

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from gateway.registry import Registry

VERSION_PATH = "/_registry/version"
UNAUTHORIZED = {"error": "unauthorized"}
BAD_VERSION = {"error": "bad_version"}
_BACKEND_VERSION = re.compile(r"[\x20-\x7e]{1,64}")
_API_VERSION = re.compile(r"[0-9]{1,7}")
_MAX_API_VERSION = 1_000_000


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def _api_version(value: str | None) -> int | None:
    if value is None or not _API_VERSION.fullmatch(value):
        return None
    number = int(value)
    if not 1 <= number <= _MAX_API_VERSION:
        return None
    return number


def _backend_version(value: str | None) -> str | None:
    if value is None or not _BACKEND_VERSION.fullmatch(value):
        return None
    return value


async def handle_version_report(request: Request, registry: Registry) -> Response:
    """Answer one version report. The request body is never read."""
    if request.method != "POST":
        return PlainTextResponse("Method not allowed", status_code=405, headers={"Allow": "POST"})

    slug = request.headers.get("x-hc-slug")
    token = _bearer_token(request.headers.get("authorization"))
    if not slug or token is None or not registry.verify_token(slug, token):
        return JSONResponse(UNAUTHORIZED, status_code=401)

    backend_version = _backend_version(request.headers.get("x-hc-backend-version"))
    api_version = _api_version(request.headers.get("x-hc-api-version"))
    if backend_version is None or api_version is None:
        return JSONResponse(BAD_VERSION, status_code=400)

    registry.set_version(slug, backend_version, api_version)
    registry.touch(slug)
    return Response(status_code=204)
