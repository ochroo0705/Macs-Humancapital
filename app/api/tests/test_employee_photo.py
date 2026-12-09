"""GET /api/v1/employees/{pk}/photo?side=<int>: one employee's photo, cut square, as the React pages link it.

The rights are the employee page's own rule (access.visible_employees): a person outside the user's data scope is
404, the same as a missing one. A photo view is not a data export, so no export-log row is written.
"""

import hashlib
import re
import struct
import zlib
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from accounts import roles
from accounts.models import AccessScope, User
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from employees.models import Employee
from employees.services import history, macs_writes
from employees.tests.conftest import hire_values, link_login
from employees.tests.helpers import next_order_number
from macs.models import EmployeePhoto
from PIL import Image

NO_BRANCH = [999_999]  # a branch id no employee has: a scope with it sees nobody

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
URL = "/api/v1/employees/{pk}/photo"


@pytest.fixture
def private_files(settings: Any, tmp_path: Any) -> None:
    settings.MEDIA_ROOT = str(tmp_path)


@pytest.fixture
def hr_user(db: None) -> User:
    user = User.objects.create_user("employee_photo_hr", password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name=roles.HR)[0])
    return user


@pytest.fixture
def outsider(db: None) -> User:
    """A signed-in user with no HR right and no login link to the employee: nothing is in their scope."""
    return User.objects.create_user("employee_photo_outsider", password=PASSWORD)


@pytest.fixture
def hired(hr_user: User) -> Employee:
    job = {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }
    return history.hire(
        hire_values(),
        {},
        start=date(2026, 1, 5),
        job=job,
        salary=Decimal("2500000"),
        by=hr_user,
        order_number="1",
        order_date=date(2026, 1, 5),
    )


def _jpeg(size: tuple[int, int] = (800, 600)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, "JPEG")
    return buffer.getvalue()


def _client(user: User | None = None) -> Client:
    client = Client()
    if user is not None:
        client.force_login(user)
    return client


def test_photo_requires_login(hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    response = _client().get(URL.format(pk=hired.pk), {"side": 80})
    assert response.status_code == 401
    assert response["Content-Type"] != "image/jpeg"


def test_photo_returns_jpeg_for_visible_employee(hr_user: User, hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 144})
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    image = Image.open(BytesIO(response.content))
    assert image.format == "JPEG" and image.size == (144, 144)


def test_photo_outside_scope_is_404(outsider: User, hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    response = _client(outsider).get(URL.format(pk=hired.pk), {"side": 80})
    assert response.status_code == 404
    assert response["Content-Type"] != "image/jpeg"


def test_photo_without_photo_is_404(hr_user: User, hired: Employee, private_files: None) -> None:
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80})
    assert response.status_code == 404


def test_photo_bad_side_is_422(hr_user: User, hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    client = _client(hr_user)
    for side in (71, 100, 0, -80):
        assert client.get(URL.format(pk=hired.pk), {"side": side}).status_code == 422


def test_photo_etag_304(hr_user: User, hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    client = _client(hr_user)
    first = client.get(URL.format(pk=hired.pk), {"side": 80})
    etag = first["ETag"]
    assert re.fullmatch(r'"[0-9a-f]{32}-80"', etag)

    again = client.get(URL.format(pk=hired.pk), {"side": 80}, HTTP_IF_NONE_MATCH=etag)
    assert again.status_code == 304
    assert again.content == b""
    assert again["ETag"] == etag

    other_side = client.get(URL.format(pk=hired.pk), {"side": 72}, HTTP_IF_NONE_MATCH=etag)
    assert other_side.status_code == 200
    assert other_side["Content-Type"] == "image/jpeg"


def test_photo_response_headers(hr_user: User, hired: Employee, private_files: None) -> None:
    macs_writes.save_photo(hired, _jpeg())
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 216})
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, max-age=86400"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert re.fullmatch(r'"[0-9a-f]{32}-216"', response["ETag"])


def _photo_on(hired: Employee) -> None:
    macs_writes.save_photo(hired, _jpeg())


def test_photo_closed_by_default_on_real_pk(hired: Employee, private_files: None) -> None:
    """The concrete route with a real pk: anonymous callers get 401 (the closed-by-default answer) and no image."""
    _photo_on(hired)
    for query in ({"side": 80}, {}):
        response = _client().get(URL.format(pk=hired.pk), query)
        assert response.status_code == 401
        assert response["Content-Type"] != "image/jpeg"
        assert not response.content.startswith(b"\xff\xd8\xff")


def test_photo_outside_data_scope_is_404(hr_user: User, hired: Employee, private_files: None) -> None:
    """An HR user who has the right but a branch scope that excludes the employee gets 404, not the image."""
    _photo_on(hired)
    AccessScope.objects.create(user=hr_user, limited=True, branch_ids=NO_BRANCH)
    client = _client(hr_user)
    assert client.get(URL.format(pk=hired.pk), {"side": 80}).status_code == 404


def test_photo_unscoped_hr_still_sees_the_same_employee(hr_user: User, hired: Employee, private_files: None) -> None:
    """The control for the scope test: the same employee answers 200 without the branch limit."""
    _photo_on(hired)
    assert _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80}).status_code == 200


def test_photo_hidden_with_matching_etag_is_404_not_304(
    hr_user: User, outsider: User, hired: Employee, private_files: None
) -> None:
    """Rights come before the ETag: a matching If-None-Match from someone who may not see the employee is 404."""
    _photo_on(hired)
    etag = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80})["ETag"]
    hidden = _client(outsider).get(URL.format(pk=hired.pk), {"side": 80}, HTTP_IF_NONE_MATCH=etag)
    assert hidden.status_code == 404

    AccessScope.objects.create(user=hr_user, limited=True, branch_ids=NO_BRANCH)
    scoped = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80}, HTTP_IF_NONE_MATCH=etag)
    assert scoped.status_code == 404


def test_photo_304_does_not_cut_the_image(
    hr_user: User, hired: Employee, private_files: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 304 is answered from the stored digest alone: the crop function is never called for it."""
    _photo_on(hired)
    client = _client(hr_user)
    etag = client.get(URL.format(pk=hired.pk), {"side": 80})["ETag"]

    def no_cut(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a 304 must not cut the image")

    monkeypatch.setattr("employees.images._cut_square", no_cut)
    again = client.get(URL.format(pk=hired.pk), {"side": 80}, HTTP_IF_NONE_MATCH=etag)
    assert again.status_code == 304


def test_photo_writes_no_file_under_media_root(
    hr_user: User, hired: Employee, private_files: None, tmp_path: Any
) -> None:
    """The crop is made in memory: serving a photo leaves no copy under MEDIA_ROOT (the /media path is public)."""
    _photo_on(hired)
    assert _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80}).status_code == 200
    assert not list(tmp_path.rglob("*"))


def test_photo_strips_exif_from_the_served_image(hr_user: User, hired: Employee, private_files: None) -> None:
    """A photo stored with camera EXIF is served as a re-encoded JPEG with no EXIF left in it."""
    exif = Image.Exif()
    exif[0x010F] = "PhoneMakerXyz"  # Make
    exif[0x0110] = "ModelQwerty"  # Model
    buffer = BytesIO()
    Image.new("RGB", (400, 300), "blue").save(buffer, "JPEG", exif=exif)
    macs_writes.save_photo(hired, buffer.getvalue())
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 144})
    assert response.status_code == 200
    served = Image.open(BytesIO(response.content))
    assert not served.getexif() and "exif" not in served.info
    assert b"PhoneMakerXyz" not in response.content and b"ModelQwerty" not in response.content


def test_photo_missing_or_non_int_side_is_400_and_does_not_echo(
    hr_user: User, hired: Employee, private_files: None
) -> None:
    _photo_on(hired)
    client = _client(hr_user)
    missing = client.get(URL.format(pk=hired.pk))
    assert missing.status_code == 400
    odd = client.get(URL.format(pk=hired.pk), {"side": "evilmarker"})
    assert odd.status_code == 400
    assert b"evilmarker" not in odd.content


def test_photo_bad_side_422_does_not_echo_the_input(hr_user: User, hired: Employee, private_files: None) -> None:
    _photo_on(hired)
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 12345})
    assert response.status_code == 422
    assert b"12345" not in response.content


def test_photo_hidden_and_no_photo_give_the_same_404(
    hr_user: User, outsider: User, hired: Employee, private_files: None
) -> None:
    """Hidden from the user and existing without a photo answer the identical 404, so neither leaks the other."""
    _photo_on(hired)
    hidden = _client(outsider).get(URL.format(pk=hired.pk), {"side": 80})
    macs_writes.save_photo(hired, None)
    no_photo = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80})
    assert hidden.status_code == no_photo.status_code == 404
    assert hidden.content == no_photo.content


def _stored_bytes(employee: Employee) -> bytes:
    return bytes(EmployeePhoto.objects.get(employee=employee).data)


def test_photo_etag_is_the_digest_of_the_stored_bytes(hr_user: User, hired: Employee, private_files: None) -> None:
    """The ETag names the stored photo the body was cut from (the digest of the same read)."""
    _photo_on(hired)
    response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80})
    assert response["ETag"] == f'"{hashlib.md5(_stored_bytes(hired), usedforsecurity=False).hexdigest()}-80"'


def test_photo_200_reads_the_stored_row_once(hr_user: User, hired: Employee, private_files: None) -> None:
    """One stored-photo read per request on the 200 path: the digest and the bytes come from the same row."""
    _photo_on(hired)
    with CaptureQueriesContext(connection) as context:
        response = _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80})
    assert response.status_code == 200
    assert sum("emp_photo" in query["sql"] for query in context.captured_queries) == 1


def test_own_record_is_visible_when_the_scope_hides_everyone_else(hired: Employee, private_files: None) -> None:
    """A signed-in employee sees their own photo even when a branch scope hides the other people."""
    employee_user = User.objects.create_user("employee_photo_self", password=PASSWORD)
    link_login(hired, employee_user)
    AccessScope.objects.create(user=employee_user, limited=True, branch_ids=NO_BRANCH)
    _photo_on(hired)
    assert _client(employee_user).get(URL.format(pk=hired.pk), {"side": 80}).status_code == 200

    stranger = history.hire(
        hire_values("УБ99112299"),
        {},
        start=date(2026, 1, 5),
        job={
            "position": macs_writes.save_position("Нягтлан"),
            "department": macs_writes.save_department("Санхүү"),
            "employee_type": "full_time",
            "status": "active",
            "contract_type": "open_ended",
        },
        salary=Decimal("2500000"),
        by=employee_user,
        order_number=next_order_number(),
        order_date=date(2026, 1, 5),
    )
    macs_writes.save_photo(stranger, _jpeg())
    assert _client(employee_user).get(URL.format(pk=stranger.pk), {"side": 80}).status_code == 404


def _png_header(width: int, height: int) -> bytes:
    """A PNG whose IHDR declares the size and whose IDAT is empty: Pillow identifies it from the header, and no pixel
    data follows."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    signature = b"\x89PNG\r\n\x1a\n"
    return signature + chunk(b"IHDR", ihdr) + chunk(b"IDAT", b"")


@pytest.mark.parametrize(("width", "height", "pillow_opens"), [(8000, 8000, True), (20000, 20000, False)])
def test_photo_header_above_the_pixel_cap_is_404_like_no_photo(
    hr_user: User, hired: Employee, private_files: None, width: int, height: int, pillow_opens: bool
) -> None:
    """A header that declares too many pixels (above our cap, or above Pillow's bomb limit) is no photo: the same
    404 body as an employee without a photo, and no decode is attempted."""
    from PIL import Image as PilImage

    header = _png_header(width, height)
    if pillow_opens:  # the precondition: the header really declares this size
        assert PilImage.open(BytesIO(header)).size == (width, height)
    else:  # above Pillow's own bomb limit, Pillow refuses at open: our check gets the same answer
        with pytest.raises(PilImage.DecompressionBombError):
            PilImage.open(BytesIO(header))
    macs_writes.save_photo(hired, header)
    client = _client(hr_user)
    oversize = client.get(URL.format(pk=hired.pk), {"side": 80})
    macs_writes.save_photo(hired, None)
    no_photo = client.get(URL.format(pk=hired.pk), {"side": 80})
    assert oversize.status_code == no_photo.status_code == 404
    assert oversize.content == no_photo.content


def test_photo_just_above_a_lowered_cap_is_404(
    hr_user: User, hired: Employee, private_files: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _photo_on(hired)  # 800 x 600 = 480 000 pixels
    monkeypatch.setattr("employees.images.MAX_PHOTO_PIXELS", 479_999)
    assert _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80}).status_code == 404
    monkeypatch.setattr("employees.images.MAX_PHOTO_PIXELS", 480_000)
    assert _client(hr_user).get(URL.format(pk=hired.pk), {"side": 80}).status_code == 200
