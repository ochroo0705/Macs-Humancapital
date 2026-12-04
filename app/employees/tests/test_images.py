import base64
import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any, cast

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils.datastructures import MultiValueDict
from PIL import Image

from employees.forms import EmployeeForm
from employees.images import (
    JPEG_SIGNATURE,
    MAX_SIDE,
    MAX_UPLOAD_BYTES,
    photo_bytes,
    photo_bytes_for,
    shrink_photo,
    thumbnail_url,
)
from employees.models import Employee
from employees.tests.helpers import next_order_number

from .conftest import hire_values


def _upload(
    size: tuple[int, int], fmt: str = "JPEG", exif: Image.Exif | None = None, color: str = "white"
) -> SimpleUploadedFile:
    buffer = BytesIO()
    image = Image.new("RGB", size, color)
    image.save(buffer, fmt, **({"exif": exif} if exif is not None else {}))
    return SimpleUploadedFile(f"big.{fmt.lower()}", buffer.getvalue(), content_type=f"image/{fmt.lower()}")


def _open(upload: SimpleUploadedFile) -> Image.Image:
    upload.seek(0)
    return Image.open(upload)


def test_large_photo_is_shrunk_to_max_side_as_jpeg() -> None:
    result = shrink_photo(_upload((3840, 2160)))
    image = _open(result)
    assert image.format == "JPEG"
    assert max(image.size) == MAX_SIDE
    assert image.size[0] == MAX_SIDE and abs(image.size[1] - MAX_SIDE * 9 / 16) <= 1  # aspect kept
    assert str(result.name).endswith(".jpg")


def test_small_photo_keeps_its_size() -> None:
    image = _open(shrink_photo(_upload((300, 400), "PNG")))
    assert image.size == (300, 400) and image.format == "JPEG"


def test_exif_orientation_is_applied_and_metadata_removed() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees when displayed
    exif[0x010F] = "PhoneMaker"
    image = _open(shrink_photo(_upload((1600, 800), exif=exif)))
    assert image.size == (MAX_SIDE // 2, MAX_SIDE)
    assert not image.getexif()


def test_transparent_png_becomes_jpeg_on_white() -> None:
    buffer = BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(buffer, "PNG")
    upload = SimpleUploadedFile("t.png", buffer.getvalue(), content_type="image/png")
    image = _open(shrink_photo(upload)).convert("RGB")
    assert image.getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.django_db
def test_form_rejects_oversized_upload() -> None:
    upload = _upload((2000, 1800), "BMP")  # uncompressed, about 10.8 MB
    assert (upload.size or 0) > MAX_UPLOAD_BYTES
    form = EmployeeForm(data={}, files=MultiValueDict({"photo": [upload]}))
    form.is_valid()
    assert "photo" in form.errors
    assert "МБ" in form.errors["photo"][0]


@pytest.mark.django_db
def test_photo_round_trip_and_replacement(hired: Employee, settings: Any, tmp_path: Path) -> None:
    from macs.models import EmployeePhoto

    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    assert thumbnail_url(hired, 80) == ""
    first = shrink_photo(_upload((800, 600))).read()
    macs_writes.save_photo(hired, first)
    url1 = thumbnail_url(hired, 80)
    second = shrink_photo(_upload((640, 640), color="red")).read()
    macs_writes.save_photo(hired, second)
    url2 = thumbnail_url(hired, 80)
    assert EmployeePhoto.objects.filter(employee=hired).count() == 1
    assert url1 != url2  # new picture, new cache file
    crop = cast(tuple[bytes, str], photo_bytes_for(hired, 80))[0]
    pixel = Image.open(BytesIO(crop)).getpixel((40, 40))
    red, green, blue = cast(tuple[int, int, int], pixel)
    assert red > 240 and green < 16 and blue < 16  # JPEG is lossy: allow a little drift
    stored = bytes(cast(bytes, EmployeePhoto.objects.get(employee=hired).data))
    assert stored == second  # raw JPEG bytes, no base64


@pytest.mark.django_db
def test_thumbnail_is_exact_square_and_writes_no_file(hired: Employee, settings: Any, tmp_path: Path) -> None:
    """The square the endpoint serves (photo_bytes_for) is exact, the same every time, and is cut in memory only:
    nothing is written under MEDIA_ROOT, so no crop can be fetched without the rights check."""
    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    data, _digest = cast(tuple[bytes, str], photo_bytes_for(hired, 80))
    assert Image.open(BytesIO(data)).size == (80, 80)
    assert photo_bytes_for(hired, 80) == (data, _digest)
    assert not list(tmp_path.rglob("*"))


@pytest.mark.django_db
def test_thumbnail_url_points_at_api(hired: Employee, settings: Any, tmp_path: Path) -> None:
    """The URL is the employee photo endpoint with the side and an 8-hex-digit version; never a /media file."""
    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    url = thumbnail_url(hired, 80)
    prefix = f"/api/v1/employees/{hired.pk}/photo?side=80&v="
    assert url.startswith(prefix) and "/media/" not in url
    version = url[len(prefix) :]
    assert re.fullmatch(r"[0-9a-f]{8}", version)  # the first 8 hex digits of the photo digest
    assert not (tmp_path / "employees" / "thumbs").exists()  # the URL writes no cache file; the endpoint does
    assert thumbnail_url(hired, 80) == url
    from employees.images import attach_photo_digests

    attach_photo_digests([hired])  # the list path gives the same URL, with no per-row query
    assert thumbnail_url(hired, 80) == url


@pytest.mark.django_db
def test_thumbnail_url_maps_side_to_nearest_allowed(hired: Employee) -> None:
    from employees.services import macs_writes

    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    version = thumbnail_url(hired, 80).split("v=")[1]
    assert thumbnail_url(hired, 72) == f"/api/v1/employees/{hired.pk}/photo?side=72&v={version}"
    assert thumbnail_url(hired, 100) == f"/api/v1/employees/{hired.pk}/photo?side=80&v={version}"
    assert thumbnail_url(hired, 200) == f"/api/v1/employees/{hired.pk}/photo?side=216&v={version}"


@pytest.mark.django_db
def test_thumbnail_url_changes_when_photo_changes(hired: Employee) -> None:
    from employees.services import macs_writes

    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    first = thumbnail_url(hired, 80)
    assert thumbnail_url(hired, 80) == first  # same photo, same URL: the browser cache stays valid
    macs_writes.save_photo(hired, shrink_photo(_upload((640, 640), color="red")).read())
    second = thumbnail_url(hired, 80)
    assert first != second and first.split("v=")[1] != second.split("v=")[1]


def _png_upload(size: tuple[int, int]) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", size, "blue").save(buffer, "PNG")
    return SimpleUploadedFile("big.png", buffer.getvalue(), content_type="image/png")


def _jpeg_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, "green").save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.mark.django_db
@pytest.mark.parametrize("encode", [False, True], ids=["raw_jpeg", "base64_jpeg"])
def test_reader_shows_raw_and_base64_jpeg(hired: Employee, settings: Any, tmp_path: Path, encode: bool) -> None:
    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    jpeg = _jpeg_bytes()
    macs_writes.save_photo(hired, base64.b64encode(jpeg) if encode else jpeg)
    assert thumbnail_url(hired, 80) != ""


@pytest.mark.django_db
def test_reader_shows_raw_png(hired: Employee, settings: Any, tmp_path: Path) -> None:
    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    buffer = BytesIO()
    Image.new("RGB", (120, 90), "blue").save(buffer, "PNG")
    macs_writes.save_photo(hired, buffer.getvalue())
    assert thumbnail_url(hired, 80) != ""


@pytest.mark.django_db
def test_reader_treats_garbage_as_no_photo(hired: Employee, settings: Any, tmp_path: Path) -> None:
    from employees.services import macs_writes

    settings.MEDIA_ROOT = str(tmp_path)
    macs_writes.save_photo(hired, b"this is not an image")
    assert thumbnail_url(hired, 80) == ""


def test_photo_bytes_rules() -> None:
    jpeg = _jpeg_bytes()
    assert photo_bytes(jpeg) == jpeg
    assert photo_bytes(base64.b64encode(jpeg)) == jpeg
    assert photo_bytes(base64.b64encode(b"hello")) is None
    assert photo_bytes(b"") is None
    assert photo_bytes(None) is None


@pytest.mark.django_db
def test_save_photo_stores_raw_jpeg(hired: Employee) -> None:
    from macs.models import EmployeePhoto

    from employees.services import macs_writes

    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    stored = bytes(cast(bytes, EmployeePhoto.objects.get(employee=hired).data))
    assert stored.startswith(JPEG_SIGNATURE)
    assert EmployeePhoto.objects.filter(employee=hired).count() == 1


@pytest.mark.django_db
def test_large_png_upload_is_stored_as_600px_jpeg(hired: Employee) -> None:
    from macs.models import EmployeePhoto

    from employees.services import macs_writes

    form = EmployeeForm(data={}, files=MultiValueDict({"photo": [_png_upload((2000, 1500))]}))
    form.is_valid()
    photo = form.photo_bytes()
    assert isinstance(photo, bytes)
    macs_writes.save_photo(hired, photo)
    stored = bytes(cast(bytes, EmployeePhoto.objects.get(employee=hired).data))
    assert stored.startswith(JPEG_SIGNATURE)
    image = Image.open(BytesIO(stored))
    assert image.format == "JPEG" and image.size == (600, 450)


@pytest.mark.django_db
def test_fix_photo_encoding_converts_base64_once(hired: Employee) -> None:
    from macs.models import EmployeePhoto

    from employees.services import macs_writes

    jpeg = _jpeg_bytes()
    macs_writes.save_photo(hired, base64.b64encode(jpeg))
    call_command("fix_photo_encoding")
    assert bytes(cast(bytes, EmployeePhoto.objects.get(employee=hired).data)) == jpeg
    call_command("fix_photo_encoding")  # second run changes nothing
    assert bytes(cast(bytes, EmployeePhoto.objects.get(employee=hired).data)) == jpeg


def test_thumbnail_keeps_the_top_of_a_tall_photo() -> None:
    """A tall photo is cut a third of the way down, not from the middle, so the head is kept (portrait crop)."""
    from PIL import Image, ImageOps

    from employees.images import THUMB_CENTERING

    tall = Image.new("RGB", (100, 300), "white")
    tall.paste((255, 0, 0), (0, 70, 100, 95))  # a red "head" in the upper third, as in a staff photo
    square = ImageOps.fit(tall, (100, 100), centering=THUMB_CENTERING)
    assert square.getpixel((50, 20)) == (255, 0, 0)  # the head is in the frame
    middle = ImageOps.fit(tall, (100, 100))
    assert (255, 0, 0) not in {middle.getpixel((50, y)) for y in range(100)}  # a middle crop loses it


@pytest.mark.django_db
def test_attach_photo_digests_hashes_lowest_id_photo(hired: Employee, actor: Any, job_values: dict[str, Any]) -> None:
    """The list lookup gives the md5 of the lowest-id photo, and "" for a person without one."""
    import hashlib

    from macs.models import EmployeePhoto

    from employees.images import attach_photo_digests
    from employees.services import history

    no_photo = history.hire(
        hire_values("УБ11223344"),
        {},
        start=date(2026, 1, 5),
        job=job_values,
        salary=Decimal("1"),
        by=actor,
        order_number=next_order_number(),
    )
    first = _jpeg_bytes((30, 30))
    EmployeePhoto.objects.create(employee=hired, data=first)  # created first, so the lower id
    EmployeePhoto.objects.create(employee=hired, data=_jpeg_bytes((40, 40)))
    attach_photo_digests([hired, no_photo])
    assert hired._photo_md5 == hashlib.md5(first, usedforsecurity=False).hexdigest()  # type: ignore[attr-defined]
    assert no_photo._photo_md5 == ""  # type: ignore[attr-defined]


@pytest.mark.django_db
def test_thumb_three_sizes_of_one_header_read_the_photo_once(hired: Employee) -> None:
    """A header calls thumb() three times on the same employee: one stored read, not three (memoised on the object)."""
    from employees.services import macs_writes

    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    with CaptureQueriesContext(connection) as context:
        urls = [thumbnail_url(hired, side) for side in (80, 160, 240)]
    assert all(urls)
    assert sum("emp_photo" in query["sql"] for query in context.captured_queries) == 1


@pytest.mark.django_db
def test_corrupt_row_gives_no_thumbnail_url(hired: Employee) -> None:
    """A stored row that is not a JPEG or PNG is no photo for a single employee: no URL. On the list path the
    pre-attached digest is used without reading the row (the batch rule), so the URL is given and the endpoint is the
    guard: it answers 404 for that row (accepted, see photo_digest)."""
    from employees.images import attach_photo_digests, stored_photo
    from employees.services import macs_writes

    macs_writes.save_photo(hired, b"this is not an image at all")
    assert thumbnail_url(hired, 80) == ""
    fresh = Employee.objects.get(pk=hired.pk)
    attach_photo_digests([fresh])
    assert thumbnail_url(fresh, 80) != ""  # accepted on the list path: no per-row read
    assert stored_photo(Employee.objects.get(pk=hired.pk)) is None  # the endpoint's validity check refuses it


@pytest.mark.django_db
def test_over_cap_row_gives_no_thumbnail_url(hired: Employee, monkeypatch: pytest.MonkeyPatch) -> None:
    """A photo over the pixel cap is no photo for the URL either, so the URL and the endpoint agree."""
    from employees.services import macs_writes

    macs_writes.save_photo(hired, shrink_photo(_upload((800, 600))).read())
    assert thumbnail_url(Employee.objects.get(pk=hired.pk), 80) != ""  # precondition: servable under the real cap
    monkeypatch.setattr("employees.images.MAX_PHOTO_PIXELS", 1000)
    assert thumbnail_url(Employee.objects.get(pk=hired.pk), 80) == ""
