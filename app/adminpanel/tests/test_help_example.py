"""The correction form service: load_help_example and save_help_example (adminpanel.help_example). The form is the one
Django's admin uses (assistant.forms.HelpExampleForm); the read-only block must match HelpExampleAdmin. No delete."""

from collections.abc import Iterator

import pytest
from accounts import audit_context
from accounts.models import User
from assistant import learning
from assistant.learning import DUPLICATE
from assistant.models import HelpExample, HelpQuestion, Outcome
from django.contrib import admin
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.http import Http404

import adminpanel.help_example as help_example_module
from adminpanel.help_example import load_help_example, save_help_example

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
QUESTION = "ажилтны мэдээлэл хаана харагдах вэ"
NEW_QUESTION = "яаж чөлөө бүртгэх вэ"
PERMS = ("assistant.view_helpexample", "assistant.add_helpexample", "assistant.change_helpexample")


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    audit_context.clear_context()
    yield
    audit_context.clear_context()


def _user(name: str, superuser: bool = False, perms: tuple[str, ...] = ()) -> User:
    """A staff user (or superuser) with the named permissions, given as "app_label.codename"."""
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=True)
    for dotted in perms:
        app_label, codename = dotted.split(".")
        user.user_permissions.add(Permission.objects.get(codename=codename, content_type__app_label=app_label))
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def actor() -> User:
    return _user("help_example_super", superuser=True)


@pytest.fixture
def editor() -> User:
    return _user("help_example_editor", perms=PERMS)


@pytest.fixture
def viewer() -> User:
    return _user("help_example_viewer", perms=("assistant.view_helpexample",))


def _source(question: str = QUESTION, allowed: str = "leave.record") -> HelpQuestion:
    return HelpQuestion.objects.create(
        question=question, entry="leave.record", outcome=Outcome.ANSWERED, allowed=allowed
    )


def _values(**changes: str | bool) -> dict[str, str | bool]:
    values: dict[str, str | bool] = {
        "question": NEW_QUESTION,
        "entry": "leave.record",
        "expected": "",
        "kind": "example",
        "active": True,
        "source": "",
    }
    values.update(changes)
    return values


def _field(out: dict, name: str) -> dict:  # type: ignore[type-arg]
    return next(item for item in out["fields"] if item["name"] == name)


def test_prefill_from_source(editor: User) -> None:
    source = _source()
    out = load_help_example(editor, None, source.pk)
    assert out["is_new"] is True
    assert out["id"] is None
    assert _field(out, "question")["value"] == QUESTION
    assert _field(out, "entry")["value"] == "leave.record"
    assert _field(out, "kind")["value"] == "example"
    assert _field(out, "active")["value"] == "true"
    assert _field(out, "source")["value"] == str(source.pk)
    assert out["readonly"]["source_id"] == source.pk
    assert out["readonly"]["source_label"] == f"Асуулт #{source.pk}"


@pytest.mark.parametrize("source", ["abc", 999999, "", "9" * 30])
def test_prefill_ignores_bad_source(editor: User, source: int | str) -> None:
    out = load_help_example(editor, None, source)
    assert _field(out, "question")["value"] == ""
    assert _field(out, "source")["value"] == ""
    assert out["readonly"]["source_id"] is None
    assert out["readonly"]["source_label"] == "—"


def test_add_sets_created_by(editor: User) -> None:
    result = save_help_example(editor, None, _values())
    assert result["ok"] is True
    assert result["form_errors"] == []
    row = HelpExample.objects.get(pk=result["id"])
    assert row.created_by == editor
    assert row.question == NEW_QUESTION
    entry = LogEntry.objects.get(object_id=str(row.pk), content_type__model="helpexample")
    assert entry.action_flag == ADDITION
    assert entry.user_id == editor.pk


def test_duplicate_question_refused_with_form_message(editor: User) -> None:
    HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    before = HelpExample.objects.count()
    result = save_help_example(editor, None, _values(question=NEW_QUESTION.upper()))
    assert result["ok"] is False
    assert DUPLICATE in result["form_errors"]
    assert HelpExample.objects.count() == before


def test_name_in_question_saves_with_warning_text(editor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(learning, "employee_names", lambda: {"номин"})
    result = save_help_example(editor, None, _values(question="Номин чөлөө авах уу"))
    assert result["ok"] is True
    assert result["warning"] == "⚠ Нэр байж магадгүй: «Номин»"


def test_clean_save_has_no_warning(editor: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(learning, "employee_names", lambda: set())
    result = save_help_example(editor, None, _values())
    assert result["ok"] is True
    assert result["warning"] == ""


def test_view_only_user_cannot_save(viewer: User) -> None:
    row = HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    before = HelpExample.objects.count()
    with pytest.raises(PermissionDenied):
        save_help_example(viewer, row.pk, _values(question="өөр асуулт"))
    with pytest.raises(PermissionDenied):
        save_help_example(viewer, None, _values(question="өөр асуулт"))
    row.refresh_from_db()
    assert row.question == NEW_QUESTION
    assert HelpExample.objects.count() == before
    assert not LogEntry.objects.filter(content_type__model="helpexample").exists()


def test_view_only_user_loads_read_only_form(viewer: User) -> None:
    row = HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    out = load_help_example(viewer, row.pk)
    assert out["can_change"] is False
    assert all(item["readonly"] for item in out["fields"])


def test_user_without_view_gets_404(actor: User) -> None:
    nobody = _user("help_example_nobody")
    row = HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    with pytest.raises(Http404):
        load_help_example(nobody, row.pk)
    with pytest.raises(Http404):
        save_help_example(nobody, row.pk, _values())


def test_change_writes_change_log(editor: User) -> None:
    row = HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    result = save_help_example(editor, row.pk, _values(question="шинэчилсэн асуулт", active=False))
    assert result["ok"] is True
    row.refresh_from_db()
    assert row.question == "шинэчилсэн асуулт"
    assert row.active is False
    entry = LogEntry.objects.get(object_id=str(row.pk), content_type__model="helpexample")
    assert entry.action_flag == CHANGE


def test_readonly_block_matches_django(editor: User) -> None:
    source = _source(allowed="leave.record,no.such.entry")
    row = HelpExample.objects.create(
        question=NEW_QUESTION, entry="leave.record", kind="example", active=True, source=source
    )
    django_admin = admin.site._registry[HelpExample]
    out = load_help_example(editor, row.pk)
    assert out["readonly"]["asker_entries"] == django_admin.asker_entries(row)
    assert out["readonly"]["asker_entries"].startswith("Асуусан хүнд боломжтой байсан: ")
    assert out["readonly"]["source_label"] == f"Асуулт #{source.pk}"


def test_readonly_block_without_source_matches_django(editor: User) -> None:
    row = HelpExample.objects.create(question=NEW_QUESTION, entry="leave.record", kind="example", active=True)
    out = load_help_example(editor, row.pk)
    assert out["readonly"]["asker_entries"] == admin.site._registry[HelpExample].asker_entries(row) == "—"


def test_no_delete_function_exported() -> None:
    assert not [name for name in dir(help_example_module) if "delete" in name.lower()]
