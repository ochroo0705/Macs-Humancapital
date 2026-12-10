# ruff: noqa: S608 - table, column and generator names are constants of this file or registry.py; values are parameters
"""Adding, changing and deleting rows of the simple directories (Лавлах мэдээлэл): POST dirs/<slug>,
PUT and DELETE dirs/<slug>/<id>.

Only the directories in EDITABLE, and in them only the columns listed: the rest of a row (CUSTOMER has 66 columns)
is the desktop program's and is left alone, new rows get the database defaults. Lengths and required columns are the
MACS schema's. Names that the database keeps unique (MANUF_REF, CAR_REF, CUSTOMER, WORKS) are checked first, so the
answer says which name is taken. A row still in use is refused by the database itself (RESTRICT foreign keys,
TR_DELCUSTOMER): `delete` turns that into DirError.

ITEM (Сэлбэг, материал) is not here: its rows carry stock, cost and accounts that only the warehouse documents may
change.
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import DatabaseError, IntegrityError, connection

from autoservice.registry import DIRECTORIES
from autoservice.views import clean

TEXT, INT, MONEY, REF, CHOICE, YESNO = "text", "int", "money", "ref", "choice", "yesno"


class DirError(ValueError):
    """The request cannot be saved; the message is shown to the user."""


@dataclass(frozen=True)
class Field:
    column: str
    label: str
    kind: str = TEXT
    size: int = 0  # TEXT: the column's length
    required: bool = False
    ref: str = ""  # REF: the directory (registry slug) the id must exist in
    choices: tuple[int, ...] = ()  # CHOICE: the allowed values (None is always allowed)


@dataclass(frozen=True)
class Editable:
    noun: str  # "Үйлдвэрлэгч": the messages' subject
    generator: str
    fields: dict[str, Field]  # API key (as registry.py names it) -> column
    unique: str = ""  # the key whose value the database keeps unique
    on_create: dict[str, Any] = field(default_factory=dict)  # NOT NULL columns the screen does not fill


def _name(column: str, size: int, label: str = "Нэр") -> Field:
    return Field(column, label, TEXT, size, required=True)


EDITABLE: dict[str, Editable] = {
    "car-types": Editable("Машины ангилал", "GEN_CAR_TYPE_ID", {"name": _name("DESCRIPTION", 20)}),
    "car-manufacturers": Editable("Үйлдвэрлэгч", "GEN_MANUF_REF_ID", {"name": _name("DESCRIPTION", 30)}, unique="name"),
    "car-makes": Editable(
        "Машины марк",
        "GEN_CAR_REF_ID",
        {
            "name": _name("DESCRIPTION", 30),
            "manufacturer_id": Field("MANUF_IDENT", "Үйлдвэрлэгч", REF, required=True, ref="car-manufacturers"),
            "car_type_id": Field("CARTYPE_IDENT", "Ангилал", REF, required=True, ref="car-types"),
        },
        unique="name",
    ),
    "work-types": Editable(
        "Ажлын ангилал",
        "GEN_WORKS_TYPE_ID",
        {
            "name": _name("DESCRIPTION", 30),
            "service_code_id": Field("SERVICEITEM_CIDENT", "Ажил үйлчилгээний улсын код", REF, ref="service-codes"),
        },
    ),
    "works": Editable(
        "Ажил үйлчилгээ",
        "GEN_WORKID",  # the one TR_WORKID uses
        {
            "code": Field("CODE", "Код", TEXT, 12),
            "name": _name("DESCRIPTION", 100, "Ажлын нэр"),
            "short_name": Field("SHORTNAME", "Товч нэр", TEXT, 15),
            "unit": Field("WORK_UNIT", "Хэмжих нэгж", TEXT, 5),
            "price": Field("PRICE", "Ажлын үнэ", MONEY, required=True),
            # WS_works: 1 Төмрийн, 2 Замаск, 3 Будаг,өнгөлөх, 4 Бусад (FINISH_SERVCARDS counts anything else as other)
            "kind": Field("WORK_TYPE", "Ажлын төрөл", CHOICE, choices=(1, 2, 3, 4)),
            # «Цаг»: shown when the work is priced by man-hours (INFO.IS_PEOPLETIME = 1)
            "people_time": Field("PEOPLE_TIME", "Цаг", MONEY),
            "car_type_id": Field("CARTYPE_IDENT", "Машины ангилал", REF, ref="car-types"),
            "work_type_id": Field("WORKSTYPE_IDENT", "Ажлын ангилал", REF, ref="work-types"),
            "norm_days": Field("NORM_DAYS", "Нормт хугацаа", INT),
            "max_days": Field("MAX_DAY", "Гарах хугацаа", INT),
            "service_code_id": Field("SERVICEITEM_CIDENT", "Ажил үйлчилгээний улсын код", REF, ref="service-codes"),
            "is_other": Field("IS_OTHER", "Бусад ажил", YESNO),
        },
        unique="name",
        # NOT NULL; COST «Үнэлгээ» is a hidden column of the desktop grid and SALE_PRICE is not on it
        on_create={"PEOPLE_TIME": 0, "COST": 0, "SALE_PRICE": 0, "IS_OTHER": "no"},
    ),
    "customers": Editable(
        "Байгууллага",
        "GEN_CUSTID",
        {
            "name": _name("DESCRIPTION", 80, "Байгууллагын нэр"),
            "code": Field("CODE", "Код", TEXT, 12),
            "register": Field("REGISTER", "Регистр", TEXT, 20),
            "phone": Field("PHONE", "Утас", TEXT, 50),
            "address": Field("ADDRESS", "Хаяг", TEXT, 90),
        },
        unique="name",
    ),
}

DAYS_LIMIT = 10_000
MONEY_LIMIT = Decimal("1e12")


def editable(slug: str) -> Editable | None:
    return EDITABLE.get(slug)


def _value(f: Field, raw: Any) -> Any:
    if f.kind == YESNO:  # a check box: 'yes' / 'no' (NullStyle = nssUnchecked)
        return "yes" if raw is True or str(raw).strip().lower() in ("yes", "1", "true") else "no"
    if f.column == "PEOPLE_TIME" and (raw is None or str(raw).strip() == ""):
        return 0  # NOT NULL
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if f.required:
            raise DirError(f"«{f.label}» заавал бөглөнө.")
        return None
    if f.kind == TEXT:
        text = str(raw).strip()
        if len(text) > f.size:
            raise DirError(f"«{f.label}» хэт урт байна ({f.size} тэмдэгтээс ихгүй).")
        return text
    if f.kind == MONEY:
        try:
            amount = Decimal(str(raw).replace(" ", "").replace(",", ""))
        except InvalidOperation:
            raise DirError(f"«{f.label}» тоо байх ёстой.") from None
        if not amount.is_finite() or amount < 0 or amount >= MONEY_LIMIT:
            raise DirError(f"«{f.label}» 0-ээс багагүй, бодит дүн байх ёстой.")
        return amount
    try:
        number = int(str(raw).strip())
    except ValueError:
        raise DirError(f"«{f.label}» буруу байна.") from None
    if f.kind == CHOICE and number not in f.choices:
        raise DirError(f"«{f.label}» буруу байна.")
    if f.kind == INT and not 0 <= number <= DAYS_LIMIT:
        raise DirError(f"«{f.label}» 0-{DAYS_LIMIT} хооронд байх ёстой.")
    if f.kind == REF and number <= 0:
        raise DirError(f"«{f.label}» буруу байна.")
    return number


def parse(slug: str, body: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    """{column: value} from the request body. `partial` (PUT): only the keys sent; else every field, required ones
    filled. Keys the directory does not edit are ignored, as the read-only `id`."""
    e = EDITABLE[slug]
    out: dict[str, Any] = {}
    for key, f in e.fields.items():
        if partial and key not in body:
            continue
        out[f.column] = _value(f, body.get(key))
    if not out:
        raise DirError("Өөрчлөх утга алга.")
    return out


def _check_refs(c: Any, e: Editable, data: dict[str, Any]) -> None:
    for f in e.fields.values():
        if f.kind != REF or data.get(f.column) is None:
            continue
        d = DIRECTORIES[f.ref]
        c.execute(f"SELECT 1 FROM {d.table} WHERE {d.pk} = %s", [data[f.column]])
        if c.fetchone() is None:
            raise DirError(f"«{f.label}» олдсонгүй.")


def _check_unique(c: Any, slug: str, e: Editable, data: dict[str, Any], pk: int | None) -> None:
    if not e.unique:
        return
    col = e.fields[e.unique].column
    if data.get(col) is None:
        return
    d = DIRECTORIES[slug]
    # Firebird compares CHAR with its padding ignored; the case as the unique index does (exact)
    c.execute(f"SELECT {d.pk} FROM {d.table} WHERE {col} = %s", [data[col]])
    for (other,) in c.fetchall():
        if pk is None or int(other) != pk:
            raise DirError(f"«{data[col]}» нэртэй {e.noun.lower()} аль хэдийн бүртгэлтэй байна.")


def _type_code(c: Any, slug: str, data: dict[str, Any], pk: int | None) -> None:
    """WS_works qryWorksWORKSTYPE_IDENTChange: choosing a work's ангилал copies the ангилал's national code onto it."""
    if slug != "works" or data.get("WORKSTYPE_IDENT") is None:
        return
    if pk is not None:
        c.execute("SELECT WORKSTYPE_IDENT FROM WORKS WHERE WORK_ID = %s", [pk])
        row = c.fetchone()
        if row and row[0] == data["WORKSTYPE_IDENT"]:
            return  # the ангилал did not change
    c.execute("SELECT SERVICEITEM_CIDENT FROM WORKS_TYPE WHERE WORKSTYPE_ID = %s", [data["WORKSTYPE_IDENT"]])
    row = c.fetchone()
    if row and row[0] is not None:
        data["SERVICEITEM_CIDENT"] = row[0]


def create(slug: str, data: dict[str, Any]) -> int:
    e, d = EDITABLE[slug], DIRECTORIES[slug]
    with connection.cursor() as c:
        _check_refs(c, e, data)
        _type_code(c, slug, data, None)
        _check_unique(c, slug, e, data, None)
        c.execute(f"SELECT GEN_ID({e.generator}, 1) FROM RDB$DATABASE")
        pk = int(c.fetchone()[0])
        row = {d.pk: pk, **e.on_create, **data}
        marks = ", ".join(["%s"] * len(row))
        try:
            c.execute(f"INSERT INTO {d.table} ({', '.join(row)}) VALUES ({marks})", list(row.values()))
        except IntegrityError:
            raise DirError(f"{e.noun} хадгалж чадсангүй: давхардсан эсвэл холбогдох утга олдсонгүй.") from None
    return pk


def update(slug: str, pk: int, data: dict[str, Any]) -> bool:
    e, d = EDITABLE[slug], DIRECTORIES[slug]
    with connection.cursor() as c:
        c.execute(f"SELECT 1 FROM {d.table} WHERE {d.pk} = %s", [pk])
        if c.fetchone() is None:
            return False
        _check_refs(c, e, data)
        _type_code(c, slug, data, pk)
        _check_unique(c, slug, e, data, pk)
        sets = ", ".join(f"{col} = %s" for col in data)
        try:
            c.execute(f"UPDATE {d.table} SET {sets} WHERE {d.pk} = %s", [*data.values(), pk])
        except IntegrityError:
            raise DirError(f"{e.noun} хадгалж чадсангүй: давхардсан эсвэл холбогдох утга олдсонгүй.") from None
    return True


def delete(slug: str, pk: int) -> bool:
    e, d = EDITABLE[slug], DIRECTORIES[slug]
    with connection.cursor() as c:
        try:
            c.execute(f"DELETE FROM {d.table} WHERE {d.pk} = %s", [pk])
        except (IntegrityError, DatabaseError):
            # a foreign key (RESTRICT) or TR_DELCUSTOMER: the row is used by cards, cars, journals...
            raise DirError(f"Энэ {e.noun.lower()} өөр бүртгэлд ашиглагдаж байгаа тул устгах боломжгүй.") from None
        return bool(c.rowcount)


def load(slug: str, pk: int) -> dict[str, Any] | None:
    """The row as GET dirs/<slug> lists it."""
    d = DIRECTORIES[slug]
    with connection.cursor() as c:
        c.execute(f"SELECT {', '.join(d.columns.values())} FROM {d.table} WHERE {d.pk} = %s", [pk])
        row = c.fetchone()
    return None if row is None else dict(zip(d.columns, (clean(v) for v in row), strict=True))
