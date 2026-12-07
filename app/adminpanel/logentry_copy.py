"""Copies the old Django admin log rows into adminpanel's AdminAction table.

Two sources, one copy function:
- the admin app's LogEntry model, when django.contrib.admin is still in the migration state (the ORM path);
- the table `django_admin_log` itself, when admin is no longer installed (a database upgraded straight to this tree
  keeps its audit rows there, and nothing else would copy them). Read with plain SQL, the table is only read.
If the table does not exist either, there is nothing to copy and the call returns 0.

Called by the 0002_copy_logentry migrations (PostgreSQL and Firebird trees) with the migration's `apps` registry, and by
the `copy_admin_log` management command with the live registry and the default connection.

Safe to run twice: a row already copied (same time, user, content type, object, flag) is skipped.
"""

from datetime import UTC
from typing import Any

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, connections

BATCH = 500
ADMIN_LOG_TABLE = "django_admin_log"
# The columns of django_admin_log that the copy reads, in the order the raw query selects them.
ADMIN_LOG_COLUMNS = (
    "action_time",
    "user_id",
    "content_type_id",
    "object_id",
    "object_repr",
    "action_flag",
    "change_message",
)
DEDUPE_KEY = ("action_time", "user_id", "content_type_id", "object_id", "action_flag")


def _copy_batch(audit: Any, rows: list[dict[str, Any]]) -> int:
    """Insert the rows that are not in AdminAction yet (by the dedupe key). Returns how many were inserted."""
    if not rows:
        return 0
    times = {row["action_time"] for row in rows}
    existing = set(audit.objects.filter(action_time__in=times).values_list(*DEDUPE_KEY))
    new = [audit(**row) for row in rows if tuple(row[key] for key in DEDUPE_KEY) not in existing]
    audit.objects.bulk_create(new)
    return len(new)


def _copy_orm(log_entry: Any, audit: Any) -> int:
    copied = 0
    last_pk = 0
    while True:
        batch = list(log_entry.objects.filter(pk__gt=last_pk).order_by("pk")[:BATCH])
        if not batch:
            return copied
        last_pk = batch[-1].pk
        copied += _copy_batch(audit, [{name: getattr(row, name) for name in ADMIN_LOG_COLUMNS} for row in batch])


def _aware(value: Any) -> Any:
    # The raw table holds naive UTC times (USE_TZ); AdminAction reads aware ones, so the dedupe key must match.
    if value is not None and getattr(value, "tzinfo", None) is None:
        return value.replace(tzinfo=UTC)
    return value


def _admin_log_names() -> set[str]:
    """The names the old log table may have here: plain, and with the HR table prefix (on Firebird the models that
    had admin installed got settings.HR_TABLE_PREFIX, lower-cased, by infohr_firebird.prefix)."""
    prefix = str(getattr(settings, "HR_TABLE_PREFIX", "") or "").lower()
    return {ADMIN_LOG_TABLE, f"{prefix}{ADMIN_LOG_TABLE}"}


def _admin_log_table(connection: Any) -> str | None:
    """The real name of the old log table in this database, or None. Matched case-insensitively (Firebird folds names
    to upper case)."""
    names = _admin_log_names()
    for name in connection.introspection.table_names():
        if name.lower() in names:
            return name
    return None


def _copy_table(connection: Any, table: str, audit: Any) -> int:
    quote = connection.ops.quote_name
    columns = ", ".join(quote(name) for name in ("id", *ADMIN_LOG_COLUMNS))
    # Identifiers come from the backend's quote_name and the table name from introspection: no user input here.
    sql = (
        f"SELECT {columns} FROM {quote(table)} WHERE {quote('id')} > %s ORDER BY {quote('id')} "  # noqa: S608
        f"{connection.ops.limit_offset_sql(0, BATCH)}"
    )
    copied = 0
    last_id = 0
    while True:
        with connection.cursor() as cursor:
            cursor.execute(sql, [last_id])
            rows = cursor.fetchall()
        if not rows:
            return copied
        last_id = rows[-1][0]
        copied += _copy_batch(
            audit,
            [{**dict(zip(ADMIN_LOG_COLUMNS, row[1:], strict=True)), "action_time": _aware(row[1])} for row in rows],
        )


def copy_logentries(apps: Any, schema_editor: Any = None) -> int:
    """Copy every admin log row not yet in AdminAction. Returns how many rows were copied (0 with no source table)."""
    connection = schema_editor.connection if schema_editor is not None else connections[DEFAULT_DB_ALIAS]
    try:
        log_entry = apps.get_model("admin", "LogEntry")
    except LookupError:
        log_entry = None
    if log_entry is not None:
        return _copy_orm(log_entry, apps.get_model("adminpanel", "AdminAction"))
    table = _admin_log_table(connection)
    if table is None:
        return 0
    return _copy_table(connection, table, apps.get_model("adminpanel", "AdminAction"))
