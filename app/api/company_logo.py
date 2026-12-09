"""GET /api/v1/company/logo: the letterhead logo file, as stored, with no login on purpose.

The sign-in page and the public welcome and self-form pages show the company logo before anyone is signed in, so this
one open GET of the company area is listed in test_closed_by_default. Only a real PNG, JPEG, WebP or SVG signature is
served; the file name and any client-supplied type are ignored. Anything else, a missing row or a missing file on disk
answers 404. The digest of the bytes is the ETag, and meta.logo_url carries its first 8 hex digits as `v`.
"""

import hashlib
import os
from typing import NamedTuple

from django.http import HttpRequest, HttpResponse
from employees.models import CompanySettings
from employees.services.photo_file import etag_matches
from ninja import Router
from ninja.errors import HttpError

company_logo_router = Router(tags=["company"])

LOGO_CACHE_CONTROL = "public, max-age=3600"
SVG_CONTENT_SECURITY_POLICY = "sandbox; default-src 'none'"
_NOT_FOUND = "Хуудас олдсонгүй"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_SVG_HEAD_BYTES = 4096


class StoredLogo(NamedTuple):
    data: bytes
    content_type: str
    digest: str  # sha256 hex of the bytes


def _sniff_content_type(data: bytes) -> str | None:
    """The media type the bytes really are, or None for anything this endpoint does not serve."""
    if data.startswith(_PNG_SIGNATURE):
        return "image/png"
    if data.startswith(_JPEG_SIGNATURE):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:_SVG_HEAD_BYTES].lstrip(b"\xef\xbb\xbf \t\r\n")
    if (head.startswith(b"<svg") or head.startswith(b"<?xml")) and b"<svg" in head:
        return "image/svg+xml"
    return None


def _read_bytes(path: str) -> bytes:
    """The whole file. A seam of its own so the tests can count the reads."""
    with open(path, "rb") as handle:
        return handle.read()


# One entry is enough: a site has one logo. Keyed on the file's identity on disk, so a replaced logo (new mtime or size)
# is read again, and an unchanged one costs one stat per call. A negative answer (not a served type) is kept too.
_cache: tuple[tuple[str, int, int], StoredLogo | None] | None = None


def stored_logo() -> StoredLogo | None:
    """The letterhead logo to serve, or None when there is none. Read, never create: no company row answers None.

    Called on every /api/v1/meta load, so an unchanged file is answered from the cache without being read or hashed."""
    global _cache
    row = CompanySettings.objects.filter(pk=1).first()
    if row is None or not row.letterhead_logo:
        return None
    path = row.letterhead_logo.path
    try:
        info = os.stat(path)  # the row names a file that is not on disk: None, as before
    except OSError:
        return None
    key = (path, info.st_mtime_ns, info.st_size)
    if _cache is not None and _cache[0] == key:
        return _cache[1]
    try:
        data = _read_bytes(path)
    except OSError:
        return None
    content_type = _sniff_content_type(data)
    logo = None if content_type is None else StoredLogo(data, content_type, hashlib.sha256(data).hexdigest())
    _cache = (key, logo)
    return logo


@company_logo_router.get("/logo", auth=None)  # anonymous on purpose: see the module docstring
def company_logo(request: HttpRequest) -> HttpResponse:
    logo = stored_logo()
    if logo is None:
        raise HttpError(404, _NOT_FOUND)
    etag = f'"{logo.digest}"'
    # The 304 carries the same headers as the 200 (minus the body), so a cache keeps the same type and policy.
    if etag_matches(request.headers.get("If-None-Match", ""), etag):
        response = HttpResponse(status=304, content_type=logo.content_type)
    else:
        response = HttpResponse(logo.data, content_type=logo.content_type)
    response["ETag"] = etag
    response["Cache-Control"] = LOGO_CACHE_CONTROL
    response["X-Content-Type-Options"] = "nosniff"
    if logo.content_type == "image/svg+xml":
        # An SVG can carry script: it runs in a sandbox with no origin and no network, and is shown inline only.
        response["Content-Security-Policy"] = SVG_CONTENT_SECURITY_POLICY
        response["Content-Disposition"] = "inline"
    return response
