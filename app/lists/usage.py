"""How many rows point at a list entry, across every table that has a foreign key to it
(production and hr). Read from the database catalogue so no link is missed (spec §5)."""

import re
from collections.abc import Iterable

from django.db import connection
from django.db.models import Model
from macs.dialect import is_firebird

REFERENCES_SQL = """
select n.nspname, c.relname, a.attname
from pg_constraint k
join pg_class c on c.oid = k.conrelid
join pg_namespace n on n.oid = c.relnamespace
join pg_attribute a on a.attrelid = k.conrelid and a.attnum = k.conkey[1]
where k.contype = 'f' and k.confrelid = to_regclass(%s) and array_length(k.conkey, 1) = 1
"""

# Firebird: a foreign key is a RDB$REF_CONSTRAINTS row that links the referencing constraint to the unique or
# primary key of the referenced table. Only single-column keys count, as in the PostgreSQL query. The table
# name is a bound parameter; the result is the referencing table and column as the catalogue stores them.
FIREBIRD_REFERENCES_SQL = """
select trim(fk.RDB$RELATION_NAME), trim(seg.RDB$FIELD_NAME)
from RDB$REF_CONSTRAINTS ref
join RDB$RELATION_CONSTRAINTS fk on fk.RDB$CONSTRAINT_NAME = ref.RDB$CONSTRAINT_NAME
join RDB$RELATION_CONSTRAINTS uq on uq.RDB$CONSTRAINT_NAME = ref.RDB$CONST_NAME_UQ
join RDB$INDEX_SEGMENTS seg on seg.RDB$INDEX_NAME = fk.RDB$INDEX_NAME
where trim(fk.RDB$CONSTRAINT_TYPE) = 'FOREIGN KEY'
  and trim(uq.RDB$RELATION_NAME) = %s
  and (select count(*) from RDB$INDEX_SEGMENTS s2 where s2.RDB$INDEX_NAME = fk.RDB$INDEX_NAME) = 1
"""

# A plain Firebird identifier (letters, digits, underscore). Catalogue names are checked against it before they
# are put into SQL text; a name that does not match is an error, never silently skipped.
_SAFE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

# Columns with no foreign key in the production schema (Firebird never declared them),
# keyed by the list table's db_table. These are checked in addition to the catalogue.
EXTRA_REFERENCES: dict[str, list[tuple[str, str]]] = {
    "deps": [("employee_history", "dep_ident"), ("movement", "old_depid"), ("movement", "new_depid")],
    "occupation": [
        ("employee_history", "occupation_ident"),
        ("movement", "old_occupid"),
        ("movement", "new_occupid"),
    ],
    "education": [("employee_history", "education_ident")],
    "graduate": [("employee_history", "graduate_ident")],
    "fired_reason": [("employee_history", "firedreason_ident")],
}


def _declared_references(table: str) -> list[tuple[str, str, str]]:
    """Production columns that the macs models declare as a foreign key to this table, even where the
    schema itself has none (the employee's marital status, nationality, ... were never constrained)."""
    from django.apps import apps
    from django.db.models import ForeignKey

    found = []
    for model in apps.get_models():
        if model._meta.app_label != "macs":
            continue
        for field in model._meta.concrete_fields:
            related = field.related_model
            if isinstance(field, ForeignKey) and isinstance(related, type) and related._meta.db_table == table:
                found.append(("public", model._meta.db_table, field.column))
    return found


def _firebird_name(name: str) -> str:
    """A Firebird identifier as the catalogue stores it (upper case when unquoted), checked before use in SQL."""
    if not _SAFE_NAME.match(name):
        raise ValueError(f"unexpected identifier in the Firebird catalogue: {name!r}")
    return name.lower()


def _firebird_references(table: str) -> list[tuple[str, str]]:
    """(table, column) pairs of every single-column foreign key that points at `table`, as lower-case names."""
    with connection.cursor() as c:
        c.execute(FIREBIRD_REFERENCES_SQL, [connection.ops.quote_name(table)])
        return [(_firebird_name(t), _firebird_name(col)) for t, col in c.fetchall()]


def _qualified(schema: str | None, table: str) -> str:
    """A table name as SQL text: plain on Firebird, schema-qualified on PostgreSQL."""
    if schema is None:
        return connection.ops.quote_name(table)
    return f'"{schema}"."{table}"'


def _reference_columns(table: str, skip: set[str]) -> list[tuple[str | None, str, str]]:
    """Every (schema, table, column) that references `table`, leaving out the tables in `skip`. The schema is None on
    Firebird, which has none here. Read once per call; both usage_count and referenced_pks use it."""
    if is_firebird():
        references: list[tuple[str | None, str, str]] = [(None, t, col) for t, col in _firebird_references(table)]
        references += [(None, t, col) for t, col in EXTRA_REFERENCES.get(table, [])]
        references += [(None, t, col) for _, t, col in _declared_references(table)]
    else:
        with connection.cursor() as c:
            c.execute(REFERENCES_SQL, [table])
            references = list(c.fetchall())
        references += [("public", t, col) for t, col in EXTRA_REFERENCES.get(table, [])]
        references += _declared_references(table)
    return sorted({ref for ref in references if ref[1] not in skip})


def usage_count(model: type[Model], pk: int, *, exclude_tables: Iterable[str] = ()) -> int:
    """Rows in any table referencing this list entry. `exclude_tables` names tables to leave out,
    such as the entry's own HR extension row, which is removed together with the entry."""
    table = model._meta.db_table
    total = 0
    with connection.cursor() as c:
        for schema, ref_table, column in _reference_columns(table, set(exclude_tables)):
            # Names come from the catalogue (checked on Firebird) and are quoted by the backend; the value is bound.
            c.execute(
                f"select count(*) from {_qualified(schema, ref_table)} "  # noqa: S608
                f"where {connection.ops.quote_name(column)} = %s",
                [pk],
            )
            total += c.fetchone()[0]
    return total


def referenced_pks(model: type[Model], pks: Iterable[int], *, exclude_tables: Iterable[str] = ()) -> set[int]:
    """The subset of `pks` that some row in another table points at (the entries whose usage_count is above zero).
    One catalogue read and one UNION query for all the referencing columns together, however many entries there are."""
    wanted = sorted({int(pk) for pk in pks})
    if not wanted:
        return set()
    references = _reference_columns(model._meta.db_table, set(exclude_tables))
    if not references:
        return set()
    marks = ", ".join(["%s"] * len(wanted))
    selects = [
        f"select {connection.ops.quote_name(column)} as ref_value from {_qualified(schema, ref_table)} "  # noqa: S608
        f"where {connection.ops.quote_name(column)} in ({marks})"
        for schema, ref_table, column in references
    ]
    with connection.cursor() as c:
        c.execute(" union ".join(selects), wanted * len(selects))
        return {int(row[0]) for row in c.fetchall() if row[0] is not None}
