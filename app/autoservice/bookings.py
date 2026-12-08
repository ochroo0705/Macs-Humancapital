# ruff: noqa: S608 - table and column names are constants of this file; values are parameters
"""Online booking (Онлайн цаг захиалга): the OB_* tables of db/schema/macs_online_booking_fb.sql.

These tables are not the desktop program's: they were added for the online booking, so this module reads and writes
all their columns. MACS tables (BRANCH, WORKS, CARS, CUSTOMER, EMPLOYEE) are only read.

Times are local wall-clock (naive datetimes), as in repairs.py. Times of day are minutes from midnight; WDAY is ISO
(1 = Monday). The slot grid (`free_slots`) is a pure function so it can be tested without a database.

Capacity: `create` locks the branch's OB_SETTINGS row (SELECT ... WITH LOCK) before it counts the bookings that
overlap the new one, so two writers cannot both take the last place of a slot.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import DatabaseError, connection

from autoservice.views import clean

STATUSES = ("pending", "confirmed", "arrived", "done", "cancelled", "noshow")
ACTIVE = ("pending", "confirmed", "arrived")  # these hold a place in the schedule
SOURCES = ("web", "app", "phone", "desk")
# Which status may follow which (the staff screen offers only these).
NEXT: dict[str, tuple[str, ...]] = {
    "pending": ("confirmed", "cancelled", "noshow"),
    "confirmed": ("arrived", "cancelled", "noshow"),
    "arrived": ("done",),
    "done": (),
    "cancelled": (),
    "noshow": (),
}
SETTING_FIELDS = {
    # API key: (column, kind, low, high)
    "bookable": ("BOOKABLE", "bool", 0, 0),
    "auto_confirm": ("AUTO_CONFIRM", "bool", 0, 0),
    "slot_minutes": ("SLOT_MINUTES", "int", 5, 480),
    "slot_capacity": ("SLOT_CAPACITY", "int", 1, 100),
    "lead_minutes": ("LEAD_MINUTES", "int", 0, 10080),
    "horizon_days": ("HORIZON_DAYS", "int", 1, 366),
    "cancel_minutes": ("CANCEL_MINUTES", "int", 0, 10080),
    "fee_amount": ("FEE_AMOUNT", "money", 0, 0),
    "public_name": ("PUBLIC_NAME", "text", 0, 80),
    "public_phone": ("PUBLIC_PHONE", "text", 0, 30),
    "address": ("ADDRESS", "text", 0, 200),
    "note": ("NOTE", "text", 0, 500),
}
DEFAULTS = {
    "bookable": False,
    "auto_confirm": False,
    "slot_minutes": 30,
    "slot_capacity": 1,
    "lead_minutes": 60,
    "horizon_days": 30,
    "cancel_minutes": 60,
    "fee_amount": 0.0,
    "public_name": None,
    "public_phone": None,
    "address": None,
    "note": None,
}


class BookingError(ValueError):
    """The request cannot be done; the message is shown to the user."""


# ------------------------------------------------------------------------------------------------ parsing helpers
def _text(body: dict[str, Any], key: str, size: int, label: str, required: bool = False) -> str | None:
    value = body.get(key)
    value = None if value is None else str(value).strip() or None
    if value is None and required:
        raise BookingError(f"{label} оруулна уу.")
    if value is not None and len(value) > size:
        raise BookingError(f"{label} {size} тэмдэгтээс урт байна.")
    return value


def _int(value: Any, label: str, low: int, high: int, required: bool = True) -> int | None:
    if value is None or value == "":
        if required:
            raise BookingError(f"{label} оруулна уу.")
        return None
    try:
        n = int(str(value).strip())
    except ValueError:
        raise BookingError(f"{label} бүхэл тоо байх ёстой.") from None
    if not low <= n <= high:
        raise BookingError(f"{label} {low}-{high} хооронд байх ёстой.")
    return n


def _money(value: Any, label: str) -> Decimal:
    try:
        m = Decimal(str(value if value not in (None, "") else 0).replace(" ", "").replace(",", ""))
    except InvalidOperation:
        raise BookingError(f"{label} тоо байх ёстой.") from None
    if m < 0:
        raise BookingError(f"{label} сөрөг байж болохгүй.")
    return m.quantize(Decimal("0.01"))


def parse_day(value: Any) -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise BookingError("Огноо буруу байна (YYYY-MM-DD).") from None


def parse_when(value: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace(" ", "T")).replace(tzinfo=None, second=0, microsecond=0)
    except ValueError:
        raise BookingError("Цаг буруу байна (YYYY-MM-DDTHH:MM).") from None


def minute_of(value: Any, label: str) -> int:
    """'09:30' or 570 -> 570."""
    if isinstance(value, int):
        n = value
    else:
        h, _, m = str(value or "").strip().partition(":")
        try:
            n = int(h) * 60 + int(m or 0)
        except ValueError:
            raise BookingError(f"{label}: цаг буруу байна (HH:MM).") from None
    if not 0 <= n <= 1440:
        raise BookingError(f"{label}: цаг 00:00-24:00 хооронд байх ёстой.")
    return n


def hhmm(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


# ------------------------------------------------------------------------------------------------ slot grid (pure)
@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    taken: int
    capacity: int

    @property
    def free(self) -> bool:
        return self.taken < self.capacity


def _peak(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]) -> int:
    """The most bookings that run at the same moment inside [start, end)."""
    inside = [(s, e) for s, e in busy if s < end and e > start]
    points = {start} | {s for s, _ in inside if s > start}
    return max((sum(1 for s, e in inside if s <= p < e) for p in points), default=0)


def free_slots(
    day: date,
    intervals: list[tuple[int, int]],
    step: int,
    capacity: int,
    duration: int,
    busy: list[tuple[datetime, datetime]],
    earliest: datetime | None = None,
) -> list[Slot]:
    """Every start time of `day` on the `step` grid of each working interval (minutes) where a job of `duration`
    minutes fits before the interval closes; `taken` is the peak of overlapping bookings during the job. Starts
    before `earliest` (now + lead time) are left out."""
    midnight = datetime.combine(day, datetime.min.time())
    out: list[Slot] = []
    for open_min, close_min in sorted(intervals):
        t = open_min
        while t + duration <= close_min:
            start = midnight + timedelta(minutes=t)
            end = start + timedelta(minutes=duration)
            if earliest is None or start >= earliest:
                out.append(Slot(start, end, _peak(start, end, busy), capacity))
            t += step
    return out


# ------------------------------------------------------------------------------------------------ database: settings
def branches() -> list[dict[str, Any]]:
    """MACS branches with their online booking state (settings NULL: not set up yet)."""
    with connection.cursor() as c:
        c.execute(
            "SELECT b.BRANCH_ID, b.DESCRIPTION, b.PHONE, b.ADDRESS, s.BRANCH_IDENT, s.BOOKABLE, s.PUBLIC_NAME "
            "FROM BRANCH b LEFT JOIN OB_SETTINGS s ON s.BRANCH_IDENT = b.BRANCH_ID ORDER BY b.BRANCH_ID"
        )
        return [
            {
                "id": r[0],
                "name": clean(r[1]),
                "phone": clean(r[2]),
                "address": clean(r[3]),
                "configured": r[4] is not None,
                "bookable": bool(r[5]),
                "public_name": clean(r[6]),
            }
            for r in c.fetchall()
        ]


def _branch_exists(c: Any, branch: int) -> bool:
    c.execute("SELECT 1 FROM BRANCH WHERE BRANCH_ID = %s", [branch])
    return c.fetchone() is not None


def load_settings(branch: int) -> dict[str, Any] | None:
    """Settings, weekly hours and day-offs of a branch; the defaults when it has none yet. None: no such branch."""
    cols = ", ".join(col for col, *_ in SETTING_FIELDS.values())
    with connection.cursor() as c:
        if not _branch_exists(c, branch):
            return None
        c.execute(f"SELECT {cols} FROM OB_SETTINGS WHERE BRANCH_IDENT = %s", [branch])
        row = c.fetchone()
        data: dict[str, Any] = dict(DEFAULTS)
        if row is not None:
            for key, value in zip(SETTING_FIELDS, row, strict=True):
                data[key] = bool(value) if SETTING_FIELDS[key][1] == "bool" else clean(value)
        c.execute(
            "SELECT WDAY, OPEN_MIN, CLOSE_MIN FROM OB_HOURS WHERE BRANCH_IDENT = %s ORDER BY WDAY, OPEN_MIN", [branch]
        )
        hours = [{"wday": w, "open": hhmm(o), "close": hhmm(cl)} for w, o, cl in c.fetchall()]
        c.execute(
            "SELECT OFF_DATE, OPEN_MIN, CLOSE_MIN, CAPACITY, NOTE FROM OB_DAY_OFF WHERE BRANCH_IDENT = %s "
            "AND OFF_DATE >= %s ORDER BY OFF_DATE",
            [branch, datetime.combine(date.today(), datetime.min.time())],
        )
        day_offs = [
            {
                "date": d.date().isoformat() if isinstance(d, datetime) else str(d)[:10],
                "open": None if o is None else hhmm(o),
                "close": None if cl is None else hhmm(cl),
                "capacity": cap,
                "note": clean(note),
            }
            for d, o, cl, cap, note in c.fetchall()
        ]
        bays = _bays(c, branch)
    return {
        "branch_id": branch,
        "configured": row is not None,
        **data,
        "hours": hours,
        "day_offs": day_offs,
        "bays": bays,
    }


def parse_settings(
    body: dict[str, Any],
) -> tuple[dict[str, Any], list[tuple[int, int, int]] | None, list[dict[str, Any]] | None]:
    """(OB_SETTINGS columns sent, hours or None when not sent, day-offs or None when not sent)."""
    cols: dict[str, Any] = {}
    for key, (col, kind, low, high) in SETTING_FIELDS.items():
        if key not in body:
            continue
        v = body[key]
        if kind == "bool":
            cols[col] = bool(v)
        elif kind == "int":
            cols[col] = _int(v, key, low, high)
        elif kind == "money":
            cols[col] = _money(v, "Хураамж")
        else:
            cols[col] = _text(body, key, high, key)
    hours = None
    if "hours" in body:
        hours = []
        for h in body["hours"] or []:
            wday = _int(h.get("wday"), "Гараг", 1, 7)
            o, cl = minute_of(h.get("open"), "Нээх цаг"), minute_of(h.get("close"), "Хаах цаг")
            if cl <= o:
                raise BookingError("Хаах цаг нээх цагаас хойш байх ёстой.")
            hours.append((wday, o, cl))
        hours.sort()
        for (w1, _o1, c1), (w2, o2, _c2) in zip(hours, hours[1:], strict=False):
            if w1 == w2 and o2 < c1:
                raise BookingError("Нэг гарагийн ажлын цагууд давхцаж байна.")
    day_offs = None
    if "day_offs" in body:
        day_offs, seen = [], set()
        for d in body["day_offs"] or []:
            day = parse_day(d.get("date"))
            if day in seen:
                raise BookingError(f"{day} өдөр давхардсан байна.")
            seen.add(day)
            o = None if d.get("open") in (None, "") else minute_of(d.get("open"), "Нээх цаг")
            cl = None if d.get("close") in (None, "") else minute_of(d.get("close"), "Хаах цаг")
            if (o is None) != (cl is None) or (o is not None and cl is not None and cl <= o):
                raise BookingError(f"{day}: нээх, хаах цагийг хоёуланг нь зөв оруулна уу (эсвэл хоёуланг хоосон).")
            day_offs.append(
                {
                    "day": day,
                    "open": o,
                    "close": cl,
                    "capacity": _int(d.get("capacity"), "Багтаамж", 0, 100, required=False),
                    "note": _text(d, "note", 200, "Тайлбар"),
                }
            )
    return cols, hours, day_offs


MAX_BAYS = 100  # = the highest SLOT_CAPACITY


def parse_bays(body: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The work bays (ажлын талбар) sent, or None when not sent. A bay without a number gets the next free one."""
    if "bays" not in body:
        return None
    raw = body["bays"] or []
    if not isinstance(raw, list):
        raise BookingError("Ажлын талбарын жагсаалт буруу байна.")
    if len(raw) > MAX_BAYS:
        raise BookingError(f"{MAX_BAYS}-аас олон ажлын талбар байж болохгүй.")
    out: list[dict[str, Any]] = []
    numbers: set[int] = set()
    names: set[str] = set()
    for b in raw:
        if not isinstance(b, dict):
            raise BookingError("Ажлын талбарын бүтэц буруу байна.")
        name = _text(b, "name", 60, "Ажлын талбарын нэр", required=True)
        assert name is not None
        if name.lower() in names:
            raise BookingError(f"«{name}» нэртэй ажлын талбар давхардсан байна.")
        names.add(name.lower())
        no = _int(b.get("no"), "Талбарын дугаар", 1, 999, required=False)
        if no is not None and no in numbers:
            raise BookingError(f"{no} дугаартай ажлын талбар давхардсан байна.")
        if no is not None:
            numbers.add(no)
        out.append(
            {
                "no": no,
                "name": name,
                "note": _text(b, "note", 200, "Тайлбар"),
                "active": b.get("active", True) is not False,
            }
        )
    for b in out:
        if b["no"] is None:
            b["no"] = next(n for n in range(1, 1000) if n not in numbers)
            numbers.add(b["no"])
    return sorted(out, key=lambda b: b["no"])


def _bays(c: Any, branch: int) -> list[dict[str, Any]]:
    c.execute("SELECT BAY_NO, NAME, NOTE, ISACTIVE FROM OB_BAYS WHERE BRANCH_IDENT = %s ORDER BY BAY_NO", [branch])
    return [{"no": n, "name": clean(name), "note": clean(note), "active": bool(a)} for n, name, note, a in c.fetchall()]


def save_settings(branch: int, user: str, body: dict[str, Any]) -> bool:
    cols, hours, day_offs = parse_settings(body)
    bays = parse_bays(body)
    active_bays = sum(1 for b in bays or [] if b["active"])
    if active_bays:
        cols["SLOT_CAPACITY"] = active_bays  # with bays, the capacity is their number
    with connection.cursor() as c:
        if not _branch_exists(c, branch):
            return False
        c.execute("SELECT 1 FROM OB_SETTINGS WHERE BRANCH_IDENT = %s WITH LOCK", [branch])
        if c.fetchone() is None:
            row = {"BRANCH_IDENT": branch, "REG_USER": user[:20], **cols}
            c.execute(
                f"INSERT INTO OB_SETTINGS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})",
                list(row.values()),
            )
        elif cols:
            sets = ", ".join(f"{col} = %s" for col in cols)
            c.execute(
                f"UPDATE OB_SETTINGS SET {sets}, MODIFIED_USER = %s WHERE BRANCH_IDENT = %s",
                [*cols.values(), user[:20], branch],
            )
        if hours is not None:
            c.execute("DELETE FROM OB_HOURS WHERE BRANCH_IDENT = %s", [branch])
            for wday, o, cl in hours:
                c.execute(
                    "INSERT INTO OB_HOURS (BRANCH_IDENT, WDAY, OPEN_MIN, CLOSE_MIN) VALUES (%s, %s, %s, %s)",
                    [branch, wday, o, cl],
                )
        if day_offs is not None:
            c.execute(
                "DELETE FROM OB_DAY_OFF WHERE BRANCH_IDENT = %s AND OFF_DATE >= %s",
                [branch, datetime.combine(date.today(), datetime.min.time())],
            )
            for d in day_offs:
                c.execute(
                    "INSERT INTO OB_DAY_OFF (BRANCH_IDENT, OFF_DATE, OPEN_MIN, CLOSE_MIN, CAPACITY, NOTE, REG_USER) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [
                        branch,
                        datetime.combine(d["day"], datetime.min.time()),
                        d["open"],
                        d["close"],
                        d["capacity"],
                        d["note"],
                        user[:20],
                    ],
                )
        if bays is not None:
            c.execute("DELETE FROM OB_BAYS WHERE BRANCH_IDENT = %s", [branch])
            for b in bays:
                c.execute(
                    "INSERT INTO OB_BAYS (BRANCH_IDENT, BAY_NO, NAME, NOTE, ISACTIVE, REG_USER) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    [branch, b["no"], b["name"], b["note"], b["active"], user[:20]],
                )
    return True


# ------------------------------------------------------------------------------------------------ database: services
SERVICE_SQL = (
    "SELECT s.OBS_ID, s.BRANCH_IDENT, s.WORK_IDENT, w.CODE, w.DESCRIPTION, s.DISPLAY_NAME, s.DURATION_MIN, "
    "s.PRICE_FROM, w.PRICE, s.SORT_NO, s.ISACTIVE FROM OB_SERVICES s JOIN WORKS w ON w.WORK_ID = s.WORK_IDENT "
)


def _service(r: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": r[0],
        "branch_id": r[1],
        "work_id": r[2],
        "work_code": clean(r[3]),
        "work_name": clean(r[4]),
        "name": clean(r[5]) or clean(r[4]),
        "display_name": clean(r[5]),
        "duration_min": r[6],
        "price_from": clean(r[7]),
        "work_price": clean(r[8]),
        "sort_no": r[9],
        "active": bool(r[10]),
    }


def services(branch: int, active_only: bool = False) -> list[dict[str, Any]]:
    where = "WHERE s.BRANCH_IDENT = %s" + (" AND s.ISACTIVE" if active_only else "")
    with connection.cursor() as c:
        c.execute(SERVICE_SQL + where + " ORDER BY s.SORT_NO, w.DESCRIPTION", [branch])
        return [_service(r) for r in c.fetchall()]


def load_service(pk: int) -> dict[str, Any] | None:
    with connection.cursor() as c:
        c.execute(SERVICE_SQL + "WHERE s.OBS_ID = %s", [pk])
        r = c.fetchone()
    return None if r is None else _service(r)


def _service_cols(body: dict[str, Any], partial: bool) -> dict[str, Any]:
    cols: dict[str, Any] = {}
    if "display_name" in body:
        cols["DISPLAY_NAME"] = _text(body, "display_name", 100, "Нэр")
    if "duration_min" in body or not partial:
        cols["DURATION_MIN"] = _int(body.get("duration_min", 60), "Үргэлжлэх хугацаа (мин)", 5, 1440)
    if "price_from" in body:
        cols["PRICE_FROM"] = None if body["price_from"] in (None, "") else _money(body["price_from"], "Үнэ")
    if "sort_no" in body:
        cols["SORT_NO"] = _int(body["sort_no"], "Эрэмбэ", -999, 9999)
    if "active" in body:
        cols["ISACTIVE"] = bool(body["active"])
    return cols


def add_service(branch: int, user: str, body: dict[str, Any]) -> int:
    work = _int(body.get("work_id"), "Ажил", 1, 2**31 - 1)
    cols = _service_cols(body, partial=False)
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM OB_SETTINGS WHERE BRANCH_IDENT = %s", [branch])
        if c.fetchone() is None:
            raise BookingError("Эхлээд салбарын тохиргоог хадгална уу.")
        c.execute("SELECT 1 FROM WORKS WHERE WORK_ID = %s", [work])
        if c.fetchone() is None:
            raise BookingError("Ийм ажил олдсонгүй.")
        c.execute("SELECT 1 FROM OB_SERVICES WHERE BRANCH_IDENT = %s AND WORK_IDENT = %s", [branch, work])
        if c.fetchone() is not None:
            raise BookingError("Энэ ажил аль хэдийн нэмэгдсэн байна.")
        c.execute("SELECT GEN_ID(GEN_OB_SERVICES_ID, 1) FROM RDB$DATABASE")
        pk = int(c.fetchone()[0])
        row = {"OBS_ID": pk, "BRANCH_IDENT": branch, "WORK_IDENT": work, "REG_USER": user[:20], **cols}
        c.execute(
            f"INSERT INTO OB_SERVICES ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values())
        )
    return pk


def update_service(pk: int, body: dict[str, Any]) -> bool:
    cols = _service_cols(body, partial=True)
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM OB_SERVICES WHERE OBS_ID = %s", [pk])
        if c.fetchone() is None:
            return False
        if cols:
            c.execute(
                f"UPDATE OB_SERVICES SET {', '.join(f'{k} = %s' for k in cols)} WHERE OBS_ID = %s", [*cols.values(), pk]
            )
    return True


def delete_service(pk: int) -> bool:
    with connection.cursor() as c:
        c.execute("DELETE FROM OB_SERVICES WHERE OBS_ID = %s", [pk])
        return bool(c.rowcount)


# ------------------------------------------------------------------------------------------------ database: slots
@dataclass(frozen=True)
class Day:
    intervals: list[tuple[int, int]]
    capacity: int
    step: int
    lead: int
    horizon: int
    bookable: bool
    note: str | None


def _day(c: Any, branch: int, day: date, lock: bool = False) -> Day | None:
    c.execute(
        "SELECT SLOT_MINUTES, SLOT_CAPACITY, LEAD_MINUTES, HORIZON_DAYS, BOOKABLE FROM OB_SETTINGS "
        "WHERE BRANCH_IDENT = %s" + (" WITH LOCK" if lock else ""),
        [branch],
    )
    s = c.fetchone()
    if s is None:
        return None
    step, capacity, lead, horizon, bookable = s
    c.execute(
        "SELECT OPEN_MIN, CLOSE_MIN, CAPACITY, NOTE FROM OB_DAY_OFF WHERE BRANCH_IDENT = %s AND OFF_DATE = %s",
        [branch, datetime.combine(day, datetime.min.time())],
    )
    off = c.fetchone()
    if off is not None:
        o, cl, cap, note = off
        intervals = [] if o is None else [(o, cl)]
        return Day(intervals, capacity if cap is None else cap, step, lead, horizon, bool(bookable), clean(note))
    c.execute(
        "SELECT OPEN_MIN, CLOSE_MIN FROM OB_HOURS WHERE BRANCH_IDENT = %s AND WDAY = %s", [branch, day.isoweekday()]
    )
    return Day([(o, cl) for o, cl in c.fetchall()], capacity, step, lead, horizon, bool(bookable), None)


def _busy(
    c: Any, branch: int, start: datetime, end: datetime, skip: int | None = None
) -> list[tuple[datetime, datetime]]:
    marks = ", ".join(["%s"] * len(ACTIVE))
    c.execute(
        f"SELECT START_TIME, END_TIME FROM OB_BOOKINGS WHERE BRANCH_IDENT = %s AND STATUS IN ({marks}) "
        "AND START_TIME < %s AND END_TIME > %s" + (" AND BOOKING_ID <> %s" if skip else ""),
        [branch, *ACTIVE, end, start, *([skip] if skip else [])],
    )
    return [(s.replace(tzinfo=None), e.replace(tzinfo=None)) for s, e in c.fetchall()]


def _duration(c: Any, branch: int, work_ids: list[int]) -> int:
    if not work_ids:
        return 0
    marks = ", ".join(["%s"] * len(work_ids))
    c.execute(
        f"SELECT SUM(DURATION_MIN) FROM OB_SERVICES WHERE BRANCH_IDENT = %s AND WORK_IDENT IN ({marks})",
        [branch, *work_ids],
    )
    return int(c.fetchone()[0] or 0)


def slots(branch: int, day: date, work_ids: list[int], minutes: int | None, staff: bool) -> dict[str, Any] | None:
    """The day's grid. Staff see every start of the day; customers only those after the lead time and inside the
    horizon, and nothing when the branch does not take online bookings."""
    with connection.cursor() as c:
        d = _day(c, branch, day)
        if d is None:
            return None
        duration = minutes or _duration(c, branch, work_ids) or d.step
        start = datetime.combine(day, datetime.min.time())
        busy = _busy(c, branch, start, start + timedelta(days=1))
    now = datetime.now().replace(second=0, microsecond=0)
    earliest = None if staff else now + timedelta(minutes=d.lead)
    grid = free_slots(day, d.intervals, d.step, d.capacity, duration, busy, earliest)
    if not staff and (not d.bookable or day > now.date() + timedelta(days=d.horizon)):
        grid = []
    return {
        "date": day.isoformat(),
        "duration_min": duration,
        "capacity": d.capacity,
        "step": d.step,
        "hours": [{"open": hhmm(o), "close": hhmm(cl)} for o, cl in sorted(d.intervals)],
        "note": d.note,
        "slots": [
            {
                "start": s.start.isoformat(timespec="minutes"),
                "end": s.end.isoformat(timespec="minutes"),
                "taken": s.taken,
                "free": s.free,
            }
            for s in grid
        ],
    }


# ------------------------------------------------------------------------------------------------ database: bookings
BOOKING_COLS = (
    "b.BOOKING_ID, b.DOC_NO, b.BRANCH_IDENT, b.START_TIME, b.END_TIME, b.STATUS, b.SOURCE, b.CUST_IDENT, b.CUST_NAME, "
    "b.PHONE, b.PHONE_VERIFIED, b.CARS_IDENT, b.CAR_NO, b.CAR_TEXT, b.MAKE_YEAR, b.NOTE, b.EMP_IDENT, b.LIFT_NO, "
    "b.SERVCARD_IDENT, b.STAFF_NOTE, b.FEE_AMOUNT, b.FEE_STATUS, b.PAID_AMOUNT, b.CANCEL_REASON, b.CONFIRMED_DATE, "
    "b.CONFIRMED_USER, b.REG_DATE, b.REG_USER, e.NAME, br.DESCRIPTION, y.NAME"
)
BOOKING_FROM = (
    "FROM OB_BOOKINGS b LEFT JOIN EMPLOYEE e ON e.EMPLOYEE_ID = b.EMP_IDENT "
    "LEFT JOIN BRANCH br ON br.BRANCH_ID = b.BRANCH_IDENT "
    "LEFT JOIN OB_BAYS y ON y.BRANCH_IDENT = b.BRANCH_IDENT AND y.BAY_NO = b.LIFT_NO "
)
BOOKING_KEYS = (
    "id",
    "doc_no",
    "branch_id",
    "start",
    "end",
    "status",
    "source",
    "customer_id",
    "customer_name",
    "phone",
    "phone_verified",
    "car_id",
    "car_no",
    "car_text",
    "make_year",
    "note",
    "employee_id",
    "lift_no",
    "repair_id",
    "staff_note",
    "fee_amount",
    "fee_status",
    "paid_amount",
    "cancel_reason",
    "confirmed_at",
    "confirmed_by",
    "created_at",
    "created_by",
    "employee_name",
    "branch_name",
    "bay_name",
)


def _works_of(c: Any, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    for chunk in (ids[i : i + 500] for i in range(0, len(ids), 500)):
        marks = ", ".join(["%s"] * len(chunk))
        c.execute(
            "SELECT bw.BOOKING_IDENT, bw.WORK_IDENT, w.DESCRIPTION, bw.QUANTITY, bw.PRICE, bw.DURATION_MIN "
            f"FROM OB_BOOKING_WORKS bw JOIN WORKS w ON w.WORK_ID = bw.WORK_IDENT WHERE bw.BOOKING_IDENT IN ({marks}) "
            "ORDER BY bw.OBW_ID",
            chunk,
        )
        for b, w, name, qty, price, dur in c.fetchall():
            out[b].append(
                {"work_id": w, "name": clean(name), "quantity": clean(qty), "price": clean(price), "duration_min": dur}
            )
    return out


def _booking(r: tuple[Any, ...]) -> dict[str, Any]:
    d = dict(zip(BOOKING_KEYS, (clean(v) for v in r), strict=True))
    d["phone_verified"] = bool(r[10])
    d["next"] = list(NEXT.get(d["status"], ()))
    return d


def list_bookings(branch: int | None, day_from: date, day_to: date, status: str | None) -> list[dict[str, Any]]:
    where = ["b.START_TIME >= %s", "b.START_TIME < %s"]
    params: list[Any] = [
        datetime.combine(day_from, datetime.min.time()),
        datetime.combine(day_to + timedelta(days=1), datetime.min.time()),
    ]
    if branch is not None:
        where.append("b.BRANCH_IDENT = %s")
        params.append(branch)
    if status:
        where.append("b.STATUS = %s")
        params.append(status)
    with connection.cursor() as c:
        c.execute(
            f"SELECT FIRST 1000 {BOOKING_COLS} {BOOKING_FROM} WHERE {' AND '.join(where)} ORDER BY b.START_TIME", params
        )
        rows = [_booking(r) for r in c.fetchall()]
        works = _works_of(c, [r["id"] for r in rows])
    for r in rows:
        r["works"] = works[r["id"]]
    return rows


def load_booking(pk: int) -> dict[str, Any] | None:
    with connection.cursor() as c:
        c.execute(f"SELECT {BOOKING_COLS} {BOOKING_FROM} WHERE b.BOOKING_ID = %s", [pk])
        r = c.fetchone()
        if r is None:
            return None
        row = _booking(r)
        row["works"] = _works_of(c, [pk])[pk]
        c.execute(
            "SELECT OLD_STATUS, NEW_STATUS, CHANGED_DATE, CHANGED_BY FROM OB_STATUS_LOG "
            "WHERE BOOKING_IDENT = %s ORDER BY OBL_ID",
            [pk],
        )
        row["history"] = [
            {"from": clean(a), "to": clean(b), "at": clean(t), "by": clean(u)} for a, b, t, u in c.fetchall()
        ]
    return row


def create_booking(user: str, body: dict[str, Any], staff: bool = True) -> int:
    """A booking taken by staff (phone, desk) or, later, by the public page. Refused when the start is outside the
    working hours or the slot is full."""
    branch = _int(body.get("branch_id"), "Салбар", 1, 2**31 - 1)
    start = parse_when(body.get("start"))
    phone = _text(body, "phone", 30, "Утасны дугаар", required=True)
    source = str(body.get("source") or ("desk" if staff else "web"))
    if source not in SOURCES:
        raise BookingError("Захиалгын суваг буруу байна.")
    car_no = _text(body, "car_no", 8, "Улсын дугаар")
    car_text = _text(body, "car_text", 80, "Машин")
    if not car_no and not car_text:
        raise BookingError("Улсын дугаар эсвэл машины мэдээлэл оруулна уу.")
    work_ids = sorted({_int(w, "Ажил", 1, 2**31 - 1) for w in body.get("work_ids") or []})  # type: ignore[type-var]
    with connection.cursor() as c:
        d = _day(c, branch, start.date(), lock=True)  # locks the branch: see the module docstring
        if d is None:
            raise BookingError("Энэ салбарт онлайн захиалгын тохиргоо хийгдээгүй байна.")
        if not staff and not d.bookable:
            raise BookingError("Энэ салбар онлайн захиалга авахгүй байна.")
        offered: dict[int, tuple[int, Any]] = {}
        if work_ids:
            marks = ", ".join(["%s"] * len(work_ids))
            c.execute(
                "SELECT s.WORK_IDENT, s.DURATION_MIN, COALESCE(s.PRICE_FROM, w.PRICE) FROM OB_SERVICES s "
                f"JOIN WORKS w ON w.WORK_ID = s.WORK_IDENT WHERE s.BRANCH_IDENT = %s AND s.WORK_IDENT IN ({marks})",
                [branch, *work_ids],
            )
            offered = {w: (dur, price) for w, dur, price in c.fetchall()}
            missing = [w for w in work_ids if w not in offered]
            if missing:
                raise BookingError("Сонгосон ажлын зарим нь энэ салбарын онлайн жагсаалтад байхгүй.")
        minutes = _int(body.get("duration_min"), "Үргэлжлэх хугацаа", 5, 1440, required=False)
        duration = minutes or sum(dur for dur, _ in offered.values()) or d.step
        end = start + timedelta(minutes=duration)
        start_min = start.hour * 60 + start.minute
        if not any(o <= start_min and start_min + duration <= cl for o, cl in d.intervals):
            raise BookingError("Сонгосон цаг ажлын цагаас гадуур байна.")
        if _peak(start, end, _busy(c, branch, start, end)) >= d.capacity:
            raise BookingError("Энэ цаг дүүрсэн байна. Өөр цаг сонгоно уу.")
        cars_id = None
        if car_no:
            c.execute("SELECT FIRST 1 CARS_ID FROM CARS WHERE UPPER(CAR_NO) = UPPER(%s)", [car_no])
            found = c.fetchone()
            cars_id = found[0] if found else None
        status = "confirmed" if body.get("confirm") and staff else "pending"
        c.execute("SELECT AUTO_CONFIRM, FEE_AMOUNT FROM OB_SETTINGS WHERE BRANCH_IDENT = %s", [branch])
        auto, fee = c.fetchone()
        if auto:
            status = "confirmed"
        fee = Decimal(0) if staff else Decimal(str(fee or 0))
        c.execute("SELECT GEN_ID(GEN_OB_BOOKINGS_ID, 1) FROM RDB$DATABASE")
        pk = int(c.fetchone()[0])
        row = {
            "BOOKING_ID": pk,
            "BRANCH_IDENT": branch,
            "START_TIME": start,
            "END_TIME": end,
            "STATUS": status,
            "SOURCE": source,
            "CUST_NAME": _text(body, "customer_name", 80, "Нэр"),
            "PHONE": phone,
            "CARS_IDENT": cars_id,
            "CAR_NO": car_no.upper() if car_no else None,
            "CAR_TEXT": car_text,
            "MAKE_YEAR": _int(body.get("make_year"), "Он", 1900, 2100, required=False),
            "NOTE": _text(body, "note", 800, "Тэмдэглэл"),
            "STAFF_NOTE": _text(body, "staff_note", 500, "Дотоод тэмдэглэл"),
            "FEE_AMOUNT": fee,
            "FEE_STATUS": "unpaid" if fee > 0 else "none",
            "REG_USER": user[:20],
            "CONFIRMED_USER": user[:20] if status == "confirmed" else None,
        }
        c.execute(
            f"INSERT INTO OB_BOOKINGS ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values())
        )
        for w in work_ids:
            dur, price = offered[w]
            c.execute(
                "INSERT INTO OB_BOOKING_WORKS (BOOKING_IDENT, WORK_IDENT, PRICE, DURATION_MIN) VALUES (%s, %s, %s, %s)",
                [pk, w, price, dur],
            )
    return pk


def _check_bay(c: Any, pk: int, branch: int, bay: int, start: datetime, end: datetime) -> None:
    """A branch with bays: the bay must be one of its active ones and free (no other active booking overlaps)."""
    bays = _bays(c, branch)
    if not bays:
        return  # no bays listed: lift_no is a free number, as before
    found = next((b for b in bays if b["no"] == bay), None)
    if found is None or not found["active"]:
        raise BookingError("Ийм идэвхтэй ажлын талбар алга.")
    marks = ", ".join(["%s"] * len(ACTIVE))
    c.execute(
        f"SELECT FIRST 1 DOC_NO, START_TIME FROM OB_BOOKINGS WHERE BRANCH_IDENT = %s AND LIFT_NO = %s "
        f"AND BOOKING_ID <> %s AND STATUS IN ({marks}) AND START_TIME < %s AND END_TIME > %s",
        [branch, bay, pk, *ACTIVE, end, start],
    )
    other = c.fetchone()
    if other is not None:
        at = other[1].strftime("%H:%M") if isinstance(other[1], datetime) else str(other[1])[11:16]
        raise BookingError(f"«{found['name']}» тухайн цагт {clean(other[0])} захиалгад ({at}) оноогдсон байна.")


def change_booking(pk: int, user: str, body: dict[str, Any]) -> bool:
    """Status (only the moves in NEXT), the assigned master and work bay (lift_no), the staff note."""
    with connection.cursor() as c:
        c.execute(
            "SELECT STATUS, BRANCH_IDENT, START_TIME, END_TIME FROM OB_BOOKINGS WHERE BOOKING_ID = %s WITH LOCK", [pk]
        )
        r = c.fetchone()
        if r is None:
            return False
        current = str(r[0]).strip()
        branch, start, end = r[1], r[2], r[3]
        cols: dict[str, Any] = {}
        if body.get("status") and body["status"] != current:
            new = str(body["status"])
            if new not in NEXT.get(current, ()):
                raise BookingError(f"«{current}» төлөвөөс «{new}» руу шилжүүлэх боломжгүй.")
            cols["STATUS"] = new
            if new == "confirmed":
                cols["CONFIRMED_USER"] = user[:20]
            if new == "cancelled":
                cols["CANCELLED_BY"] = user[:20]
                cols["CANCEL_REASON"] = _text(body, "reason", 200, "Шалтгаан")
        if "employee_id" in body:
            emp = _int(body["employee_id"], "Мастер", 1, 2**31 - 1, required=False)
            if emp is not None:
                c.execute("SELECT 1 FROM EMPLOYEE WHERE EMPLOYEE_ID = %s", [emp])
                if c.fetchone() is None:
                    raise BookingError("Ийм ажилтан олдсонгүй.")
            cols["EMP_IDENT"] = emp
        if "lift_no" in body:
            lift = _int(body["lift_no"], "Ажлын талбар", 0, 999, required=False) or None
            if lift is not None:
                _check_bay(c, pk, branch, lift, start, end)
            cols["LIFT_NO"] = lift
        if "staff_note" in body:
            cols["STAFF_NOTE"] = _text(body, "staff_note", 500, "Дотоод тэмдэглэл")
        if not cols:
            return True
        cols["MODIFIED_USER"] = user[:20]
        try:
            c.execute(
                f"UPDATE OB_BOOKINGS SET {', '.join(f'{k} = %s' for k in cols)} WHERE BOOKING_ID = %s",
                [*cols.values(), pk],
            )
        except DatabaseError:
            raise BookingError("Захиалгыг хадгалж чадсангүй.") from None
    return True


def employees() -> list[dict[str, Any]]:
    with connection.cursor() as c:
        c.execute("SELECT EMPLOYEE_ID, NAME, SURNAME, POST FROM EMPLOYEE ORDER BY NAME")
        return [{"id": r[0], "name": clean(r[1]), "surname": clean(r[2]), "post": clean(r[3])} for r in c.fetchall()]
