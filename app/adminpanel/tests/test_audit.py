"""The admin panel's own audit table (AdminAction): the row written by audit.log_action, the plain-text message of
audit.change_message, the copy of Django admin's LogEntry rows (migration 0002_copy_logentry), and no row for a save
that fails."""

import datetime
import importlib
from io import StringIO

import pytest
from accounts.models import User
from django import forms
from django.apps import apps as django_apps
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from leave.models import AnnualLeaveRule

from adminpanel import audit
from adminpanel.models import ADDITION, CHANGE, AdminAction
from adminpanel.service import save_form

pytestmark = pytest.mark.django_db

COPY = importlib.import_module("adminpanel.migrations.0002_copy_logentry")


def _rule() -> AnnualLeaveRule:
    return AnnualLeaveRule.objects.create(
        effective_from=datetime.date(2030, 1, 1), base_days=15, base_days_minor_or_disabled=20, brackets=[]
    )


def test_log_action_writes_row(admin_user: User) -> None:
    rule = _rule()
    row = audit.log_action(admin_user, rule, CHANGE, "Changed: Base days.")
    row.refresh_from_db()
    assert row.user_id == admin_user.pk
    assert row.content_type_id == ContentType.objects.get_for_model(AnnualLeaveRule).pk
    assert row.object_id == str(rule.pk)
    assert row.object_repr == str(rule)[:200]
    assert row.action_flag == CHANGE
    assert row.change_message == "Changed: Base days."
    assert row.action_time <= timezone.now()


def test_log_action_keeps_object_repr_to_200_characters(admin_user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(AnnualLeaveRule, "__str__", lambda self: "x" * 300)
    row = audit.log_action(admin_user, _rule(), ADDITION)
    assert len(row.object_repr) == 200


def test_change_message_lists_changed_labels() -> None:
    class Sample(forms.Form):
        name = forms.CharField(label="Name")
        code = forms.CharField()
        secret = forms.CharField(label="Secret")

    form = Sample(
        data={"name": "B", "code": "same", "secret": "new-value"},
        initial={"name": "A", "code": "same", "secret": "old"},
    )
    assert form.is_valid()
    assert audit.change_message(form) == "Changed: Name, Secret."
    assert "new-value" not in audit.change_message(form)
    assert audit.change_message(form, added=True) == "Added."
    assert audit.change_message(None) == ""


def test_change_message_empty_when_nothing_changed() -> None:
    class Sample(forms.Form):
        name = forms.CharField(label="Name")

    form = Sample(data={"name": "A"}, initial={"name": "A"})
    assert form.is_valid()
    assert audit.change_message(form) == ""


def test_copy_migration_does_nothing_without_admin_model() -> None:
    class NoAdmin:
        def get_model(self, app_label: str, model_name: str) -> None:
            raise LookupError(f"{app_label}.{model_name}")

    before = AdminAction.objects.count()
    COPY.forward(NoAdmin(), None)
    assert AdminAction.objects.count() == before


# --- The raw django_admin_log table (admin is no longer installed, so the copy reads the table with SQL). ---

ADMIN_LOG_DDL = (
    "CREATE TABLE django_admin_log ("
    " id INTEGER PRIMARY KEY, action_time TIMESTAMP NOT NULL, user_id INTEGER NOT NULL,"
    " content_type_id INTEGER, object_id TEXT, object_repr VARCHAR(200) NOT NULL,"
    " action_flag SMALLINT NOT NULL, change_message TEXT NOT NULL)"
)
WHEN = datetime.datetime(2030, 1, 2, 3, 4, 5)  # naive UTC, as the old table stores it


@pytest.fixture
def admin_log_table() -> None:
    # CREATE TABLE is rolled back with the test transaction on PostgreSQL and SQLite. Firebird DDL is not transactional.
    if connection.vendor not in ("postgresql", "sqlite"):
        pytest.skip(f"DDL is not rolled back on {connection.vendor}; the raw copy is tested on PostgreSQL")
    with connection.cursor() as cursor:
        cursor.execute(ADMIN_LOG_DDL)


def _old_row(
    pk: int, content_type_id: int, user_id: int, object_id: str, flag: int, when: datetime.datetime = WHEN
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO django_admin_log (id, action_time, user_id, content_type_id, object_id, object_repr,"
            " action_flag, change_message) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [pk, when, user_id, content_type_id, object_id, "old repr", flag, "Changed: Base days."],
        )


def test_copy_moves_rows_from_the_old_admin_log_table(admin_log_table: None, admin_user: User) -> None:
    ct = ContentType.objects.get_for_model(AnnualLeaveRule).pk
    _old_row(1, ct, admin_user.pk, "7", CHANGE)
    _old_row(2, ct, admin_user.pk, "8", ADDITION)
    assert COPY.copy_logentries(django_apps, None) == 2
    row = AdminAction.objects.get(object_id="7")
    assert row.user_id == admin_user.pk
    assert row.content_type_id == ct
    assert row.object_repr == "old repr"
    assert row.action_flag == CHANGE
    assert row.change_message == "Changed: Base days."
    assert row.action_time == WHEN.replace(tzinfo=datetime.UTC)
    assert AdminAction.objects.count() == 2


def test_copy_from_the_old_table_is_idempotent(admin_log_table: None, admin_user: User) -> None:
    ct = ContentType.objects.get_for_model(AnnualLeaveRule).pk
    _old_row(1, ct, admin_user.pk, "7", CHANGE)
    assert COPY.copy_logentries(django_apps, None) == 1
    assert COPY.copy_logentries(django_apps, None) == 0
    assert AdminAction.objects.count() == 1


def test_same_object_and_time_for_two_content_types_both_copy(admin_log_table: None, admin_user: User) -> None:
    ct_rule = ContentType.objects.get_for_model(AnnualLeaveRule).pk
    ct_user = ContentType.objects.get_for_model(User).pk
    _old_row(1, ct_rule, admin_user.pk, "7", CHANGE)
    _old_row(2, ct_user, admin_user.pk, "7", CHANGE)
    assert COPY.copy_logentries(django_apps, None) == 2
    assert AdminAction.objects.filter(object_id="7").count() == 2


def test_absent_old_table_is_a_quiet_no_op() -> None:
    assert "django_admin_log" not in connection.introspection.table_names()
    before = AdminAction.objects.count()
    assert COPY.copy_logentries(django_apps, None) == 0
    assert AdminAction.objects.count() == before


def test_copy_admin_log_command_prints_the_count(admin_log_table: None, admin_user: User) -> None:
    ct = ContentType.objects.get_for_model(AnnualLeaveRule).pk
    _old_row(1, ct, admin_user.pk, "7", CHANGE)
    out = StringIO()
    call_command("copy_admin_log", stdout=out)
    assert "Copied 1 admin log row(s)" in out.getvalue()
    call_command("copy_admin_log", stdout=out)
    assert "Copied 0 admin log row(s)" in out.getvalue()


def test_failed_save_leaves_no_action(admin_user: User) -> None:
    before = AdminAction.objects.count()
    result = save_form(admin_user, "annual-leave-rule", None, {"effective_from": "not-a-date"})
    assert result["ok"] is False
    assert AdminAction.objects.count() == before


# --- The old log table's name: plain, or with the HR table prefix (Firebird). Stubbed introspection, no database. ---


class _StubIntrospection:
    def __init__(self, names: list[str]) -> None:
        self._names = names

    def table_names(self) -> list[str]:
        return list(self._names)


class _StubConnection:
    def __init__(self, names: list[str]) -> None:
        self.introspection = _StubIntrospection(names)


def test_old_log_table_is_found_with_the_hr_prefix(settings) -> None:  # type: ignore[no-untyped-def]
    from adminpanel import logentry_copy

    settings.HR_TABLE_PREFIX = "IHR_"
    conn = _StubConnection(["HR_EMPLOYEES", "IHR_DJANGO_ADMIN_LOG"])
    assert logentry_copy._admin_log_table(conn) == "IHR_DJANGO_ADMIN_LOG"


def test_old_log_table_is_found_without_a_prefix(settings) -> None:  # type: ignore[no-untyped-def]
    from adminpanel import logentry_copy

    settings.HR_TABLE_PREFIX = ""
    assert logentry_copy._admin_log_table(_StubConnection(["django_admin_log"])) == "django_admin_log"


def test_old_log_table_with_another_prefix_is_not_found(settings) -> None:  # type: ignore[no-untyped-def]
    from adminpanel import logentry_copy

    settings.HR_TABLE_PREFIX = "IHR_"
    assert logentry_copy._admin_log_table(_StubConnection(["XYZ_DJANGO_ADMIN_LOG", "HR_DEPARTMENTS"])) is None
