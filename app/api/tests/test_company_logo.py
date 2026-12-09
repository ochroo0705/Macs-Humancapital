"""GET /api/v1/company/logo: the letterhead logo, public on purpose (sign-in and welcome pages show it before login).

The answer is decided by the file's real signature, never by its name. Anything that is not PNG, JPEG, WebP or SVG,
a missing row, a missing file on disk and a row without a logo all answer 404. The meta payload points at this URL
with a version tag, and no /api payload carries a /media address for the logo.
"""

import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from accounts.models import User
from django.core.files.base import ContentFile
from django.test import Client
from employees.models import CompanySettings
from PIL import Image

from api import company_logo

pytestmark = pytest.mark.django_db

LOGO = "/api/v1/company/logo"
PASSWORD = "x-long-pass-123"  # noqa: S105
SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@pytest.fixture(autouse=True)
def _private_files(settings: Any, tmp_path: Path) -> Iterator[None]:
    settings.ORDER_FILES_ROOT = tmp_path
    yield


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(buffer, "PNG")
    return buffer.getvalue()


def _store_logo(name: str, data: bytes) -> CompanySettings:
    row, _ = CompanySettings.objects.get_or_create(pk=1, defaults={"name": "Жишээ ХХК"})
    row.letterhead_logo.save(name, ContentFile(data), save=True)
    return row


def test_logo_public_no_login(client: Client) -> None:
    data = _png_bytes()
    _store_logo("logo.png", data)

    response = client.get(LOGO)  # no login on purpose

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content == data
    assert response["Cache-Control"] == "public, max-age=3600"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["ETag"].startswith('"') and response["ETag"].endswith('"')


def test_logo_404_without_logo(client: Client) -> None:
    # No company row at all.
    assert client.get(LOGO).status_code == 404

    # A row with no logo stored.
    CompanySettings.objects.create(pk=1, name="Жишээ ХХК")
    assert client.get(LOGO).status_code == 404

    # A logo recorded in the row whose file is gone from disk.
    row = _store_logo("gone.png", _png_bytes())
    Path(row.letterhead_logo.path).unlink()
    assert client.get(LOGO).status_code == 404


def test_logo_rejects_html_disguised_as_png(client: Client) -> None:
    _store_logo("logo.png", b"<!DOCTYPE html><html><script>alert(1)</script></html>")

    response = client.get(LOGO)

    assert response.status_code == 404
    assert b"<script>" not in response.content


def test_logo_svg_is_sandboxed(client: Client) -> None:
    _store_logo("logo.svg", SVG)

    response = client.get(LOGO)

    assert response.status_code == 200
    assert response["Content-Type"] == "image/svg+xml"
    assert response["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert response["Content-Disposition"] == "inline"
    assert response["X-Content-Type-Options"] == "nosniff"


def test_logo_etag_304(client: Client) -> None:
    _store_logo("logo.png", _png_bytes())
    first = client.get(LOGO)
    etag = first["ETag"]

    again = client.get(LOGO, HTTP_IF_NONE_MATCH=etag)

    assert again.status_code == 304
    assert again.content == b""
    assert again["ETag"] == etag
    assert client.get(LOGO, HTTP_IF_NONE_MATCH='"other"').status_code == 200


def test_meta_logo_url_points_at_api(client: Client) -> None:
    _store_logo("logo.png", _png_bytes())

    logo_url = client.get("/api/v1/meta").json()["company"]["logo_url"]

    assert logo_url is not None
    assert logo_url.startswith(f"{LOGO}?v=")
    assert len(logo_url.removeprefix(f"{LOGO}?v=")) == 8
    assert "/media/" not in logo_url
    assert client.get(logo_url).status_code == 200


def test_meta_logo_url_none_when_not_served(client: Client) -> None:
    _store_logo("logo.png", b"<html>not a picture</html>")

    assert client.get("/api/v1/meta").json()["company"]["logo_url"] is None


def test_company_admin_payload_has_no_media_url(client: Client) -> None:
    _store_logo("logo.png", _png_bytes())
    admin = User.objects.create_user("logo_admin", password=PASSWORD, is_staff=True, is_superuser=True)
    client.force_login(admin)

    admin_body = client.get("/api/v1/admin-company").content.decode()
    meta_body = client.get("/api/v1/meta").content.decode()

    assert "/media/" not in admin_body
    assert "/media/" not in meta_body
    assert "logo.png" in admin_body  # the admin screen still shows the stored file's name


@pytest.fixture
def _fresh_logo_cache() -> Iterator[None]:
    company_logo._cache = None  # the one-entry cache must not leak between tests
    yield
    company_logo._cache = None


def _image_bytes(fmt: str, size: tuple[int, int] = (4, 4)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (30, 120, 200)).save(buffer, fmt)
    return buffer.getvalue()


def test_logo_jpeg_and_webp_served(client: Client, _fresh_logo_cache: None) -> None:
    jpeg = _image_bytes("JPEG")
    _store_logo("logo.jpg", jpeg)
    response = client.get(LOGO)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response.content == jpeg

    webp = _image_bytes("WEBP")
    _store_logo("logo.webp", webp)  # the row now points at the WebP file
    response = client.get(LOGO)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/webp"
    assert response.content == webp


def test_png_named_svg_is_served_as_png(client: Client, _fresh_logo_cache: None) -> None:
    data = _png_bytes()
    _store_logo("logo.svg", data)  # the bytes decide, not the name

    response = client.get(LOGO)

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content == data
    # The site-wide CSP from config.middleware may be present; the SVG sandbox policy must not be.
    assert response.get("Content-Security-Policy") != "sandbox; default-src 'none'"
    assert "Content-Disposition" not in response


def test_304_carries_the_same_type_and_cache_headers(client: Client, _fresh_logo_cache: None) -> None:
    _store_logo("logo.svg", SVG)
    first = client.get(LOGO)

    again = client.get(LOGO, HTTP_IF_NONE_MATCH=first["ETag"])

    assert again.status_code == 304
    assert again["Content-Type"] == "image/svg+xml"
    assert again["Cache-Control"] == "public, max-age=3600"
    assert again["ETag"] == first["ETag"]
    assert again["Content-Security-Policy"] == "sandbox; default-src 'none'"


def test_unchanged_file_is_read_once_across_meta_calls(
    client: Client, monkeypatch: pytest.MonkeyPatch, _fresh_logo_cache: None
) -> None:
    _store_logo("logo.png", _png_bytes())
    reads: list[str] = []
    real_read = company_logo._read_bytes

    def counting_read(path: str) -> bytes:
        reads.append(path)
        return real_read(path)

    monkeypatch.setattr(company_logo, "_read_bytes", counting_read)

    first = client.get("/api/v1/meta").json()["company"]["logo_url"]
    second = client.get("/api/v1/meta").json()["company"]["logo_url"]
    client.get(LOGO)

    assert first == second
    assert len(reads) == 1


def test_changed_file_gets_a_new_digest(client: Client, _fresh_logo_cache: None) -> None:
    row = _store_logo("logo.png", _png_bytes())
    first_url = client.get("/api/v1/meta").json()["company"]["logo_url"]

    replacement = _image_bytes("PNG", size=(9, 7))  # another size, so the file's size changes too
    Path(row.letterhead_logo.path).write_bytes(replacement)
    second_url = client.get("/api/v1/meta").json()["company"]["logo_url"]

    assert second_url != first_url
    assert client.get(LOGO).content == replacement
