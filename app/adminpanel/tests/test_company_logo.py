"""The letterhead logo in the company settings save: the Django form's rules (2 MB, PNG or JPEG, 25 megapixels), clear,
keep, and what the audit line says about a file."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from accounts import audit_context
from accounts.models import SystemLogEntry, User
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from employees.models import CompanySettings
from PIL import Image

from adminpanel.company import save_company

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
SIZE_MESSAGE = "Лого 2 МБ-аас ихгүй байх ёстой."
READ_MESSAGE = "Лого зургийг уншиж чадсангүй. PNG эсвэл JPG файл оруулна уу."
FORMAT_MESSAGE = "Лого зөвхөн PNG эсвэл JPG форматтай байх ёстой."
PIXELS_MESSAGE = "Лого зургийн хэмжээ 25 мегапикселээс хэтрэхгүй байх ёстой."


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    audit_context.clear_context()
    yield
    audit_context.clear_context()


@pytest.fixture
def private_files(settings: Any, tmp_path: Path) -> None:
    settings.ORDER_FILES_ROOT = tmp_path


@pytest.fixture
def actor() -> User:
    user = User.objects.create_user("company_logo_actor", password=PASSWORD, is_superuser=True, is_staff=True)
    change = Permission.objects.get(content_type__app_label="employees", codename="change_companysettings")
    user.user_permissions.add(change)
    audit_context.set_context(user, None)
    return User.objects.get(pk=user.pk)


def _values(**changes: Any) -> dict[str, Any]:
    """A complete, valid set of values for every field the page sends (the logo travels apart)."""
    values: dict[str, Any] = {
        "name": "Тест ХХК",
        "director_name": "Бат",
        "letterhead_lines": "",
        "letterhead_logo_place": "left",
        "letterhead_text_align": "left",
        "letterhead_logo_size": "medium",
        "letterhead_rule": True,
        "letterhead_every_page": False,
        "soon_days": "30",
        "selfform_base_url": "",
        "selfform_notice": "",
        "selfform_retention_days": "30",
        "selfform_default_hours": "72",
        "self_edit_approval_fields": [],
        "enforce_position_slots": True,
        "governed_sql_enabled": True,
        "report_corrections": True,
        "module_slots": True,
        "module_recruitment": True,
    }
    values.update({flag: True for flag in CompanySettings.ORDER_FLAGS.values()})
    values.update(changes)
    return values


def _image(fmt: str = "PNG", size: tuple[int, int] = (4, 4)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, fmt)
    return buffer.getvalue()


def _upload(name: str, data: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type="application/octet-stream")


def _logo_name() -> str:
    row = CompanySettings.objects.filter(pk=1).first()
    return "" if row is None else row.letterhead_logo.name or ""


def test_valid_png_saved_and_has_logo(actor: User, private_files: None) -> None:
    result = save_company(actor, _values(), _upload("logo.png", _image()), False)

    assert result == {"ok": True, "id": 1, "form_errors": [], "field_errors": {}}
    name = _logo_name()
    assert name.endswith(".png")
    assert CompanySettings.objects.get(pk=1).letterhead_logo.path


def test_jpeg_logo_accepted(actor: User, private_files: None) -> None:
    result = save_company(actor, _values(), _upload("logo.jpg", _image("JPEG")), False)

    assert result["ok"] is True
    assert _logo_name() != ""


def test_not_an_image_refused_old_logo_kept(actor: User, private_files: None) -> None:
    save_company(actor, _values(), _upload("logo.png", _image()), False)
    kept = _logo_name()

    result = save_company(actor, _values(), _upload("logo.png", b"this is not a picture"), False)

    assert result["ok"] is False
    assert list(result["field_errors"]) == ["letterhead_logo"]
    assert result["field_errors"]["letterhead_logo"] == [READ_MESSAGE]
    assert _logo_name() == kept


def test_gif_refused(actor: User, private_files: None) -> None:
    result = save_company(actor, _values(), _upload("logo.png", _image("GIF")), False)

    assert result["ok"] is False
    assert result["field_errors"] == {"letterhead_logo": [FORMAT_MESSAGE]}
    assert _logo_name() == ""


def test_over_2mb_refused(actor: User, private_files: None) -> None:
    too_big = b"\0" * (2 * 1024 * 1024 + 1)

    result = save_company(actor, _values(), _upload("big.png", too_big), False)

    assert result["ok"] is False
    assert result["field_errors"] == {"letterhead_logo": [SIZE_MESSAGE]}
    assert _logo_name() == ""


def test_over_25_megapixels_refused(actor: User, private_files: None) -> None:
    # 5100 x 5100 is 26 million pixels, but a one-colour picture is a small file
    picture = _image(size=(5100, 5100))
    assert len(picture) < 2 * 1024 * 1024

    result = save_company(actor, _values(), _upload("huge.png", picture), False)

    assert result["ok"] is False
    assert result["field_errors"] == {"letterhead_logo": [PIXELS_MESSAGE]}
    assert _logo_name() == ""


def test_clear_removes_logo(actor: User, private_files: None) -> None:
    save_company(actor, _values(), _upload("logo.png", _image()), False)
    assert _logo_name() != ""

    result = save_company(actor, _values(), None, True)

    assert result["ok"] is True
    assert _logo_name() == ""


def test_save_without_file_keeps_logo(actor: User, private_files: None) -> None:
    save_company(actor, _values(), _upload("logo.png", _image()), False)
    kept = _logo_name()

    result = save_company(actor, _values(name="Өөр нэр"), None, False)

    assert result["ok"] is True
    assert _logo_name() == kept


def test_logo_bytes_never_in_audit_message(actor: User, private_files: None) -> None:
    save_company(actor, _values(), None, False)
    picture = _image()

    save_company(actor, _values(), _upload("logo.png", picture), False)

    lines = list(SystemLogEntry.objects.filter(action="setting_changed").order_by("id"))
    logo_lines = [change for entry in lines for change in entry.changes if change["new"] == "(файл)"]
    assert logo_lines, "the logo change must be written as «(файл)»"
    text = json.dumps([entry.changes for entry in lines], ensure_ascii=False) + " ".join(e.message for e in lines)
    assert "IHDR" not in text
    assert "PNG" not in text


def test_clear_and_new_file_together_refused_like_django(actor: User, private_files: None) -> None:
    save_company(actor, _values(), _upload("first.png", _image()), False)
    kept = _logo_name()

    # Django's clearable file input: a new file and the clear box together are a contradiction, not "new file wins".
    result = save_company(actor, _values(), _upload("second.png", _image()), True)

    assert result["ok"] is False
    assert list(result["field_errors"]) == ["letterhead_logo"]
    assert _logo_name() == kept
