# ruff: noqa: S608  -- SQL text here is built only from constants of this module and %s marks; values are parameters
"""The vehicle handover act of a repair card (Машин хүлээлцэх акт / Оношлогоо бичих): what was handed over with the car.

The desktop program opens it from the card's "Хүлээж авах" button. MACS keeps it in its own tables:
  * SERVCARD_ACT: one row per item handed over (DESCRIPTION, QUANTITY, NOTE = Тайлбар #1, NOTE2 = Тайлбар #2,
    IS_CHECKED = Шалгасан), keyed by card, car type and DESCRIPTION, so an item appears once per card;
  * CAR_TEMPLATE: the usual items per car type (CAR_TYPE), which "Загвар татах" pulls into the act;
  * SERVCARD_OTHERINFO: the "Бусад мэдээлэл" tab, one row per card: ACT_DATE (Огноо, a day), NOTE (Бусад),
    PIC1 (Урдаас харсан байдал) and PIC2 (Хажуугаас харсан байдал), pictures kept as image bytes in binary BLOBs;
  * SERVCARDS.TMPLT_ACCEPTED = 1 once the act is approved (Батлах); an approved act is not changed any more.
The car type is the card's model's (SERVCARDS.CAR_IDENT -> CAR_REF.CARTYPE_IDENT). No trigger or procedure of the
database uses these tables: all of it is here.
"""

import base64
import binascii
import logging
import re
from datetime import date, datetime
from typing import Any

from django.db import connection

from autoservice.quotes import QuoteError, _text
from autoservice.repairs import AGGREGATE, DB_MESSAGES, FINISHED, RepairLocked

# Character lengths of the columns (UTF8): DESCRIPTION 50, NOTE / NOTE2 200.
NAME_MAX = 50
NOTE_MAX = 200
MAX_ITEMS = 300
QTY_MAX = 1_000_000

log = logging.getLogger(__name__)

# "Бусад мэдээлэл": SERVCARD_OTHERINFO. OTHER_NOTE_MAX is NOTE's length (UTF8 characters).
OTHER_NOTE_MAX = 200
# A picture as stored: at most this many bytes (the screen shrinks photos before sending them).
IMAGE_MAX = 512 * 1024
IMAGE_TYPES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"GIF8": "image/gif",
    b"BM": "image/bmp",
}
DATA_URL = re.compile(r"data:(image/(?:jpeg|png|gif|bmp));base64,([A-Za-z0-9+/=\s]+)")

ACCEPTED_MESSAGE = "Акт батлагдсан тул өөрчлөх боломжгүй."
NO_CAR_TYPE = "Машины ангилал тодорхойгүй байна. Автомашины маркт ангилал оноож өгнө үү (Лавлах › Автомашины лавлах)."


def _card(c: Any, pk: int, kind: int) -> dict[str, Any] | None:
    """Status, approval and car type of a card of `kind`; None when there is no such card."""
    c.execute(
        "SELECT COALESCE(s.SERV_STATUS, 0), COALESCE(s.TMPLT_ACCEPTED, 0), r.CARTYPE_IDENT, t.DESCRIPTION "
        "FROM SERVCARDS s LEFT JOIN CAR_REF r ON r.CAR_ID = s.CAR_IDENT "
        "LEFT JOIN CAR_TYPE t ON t.CARTYPE_ID = r.CARTYPE_IDENT "
        "WHERE s.SERVCARD_ID = %s AND s.SERVCARD_TYPE = %s",
        [pk, kind],
    )
    row = c.fetchone()
    if row is None:
        return None
    status, accepted, car_type_id, car_type = row
    return {
        "finished": int(status) == FINISHED,
        "accepted": int(accepted) == 1,
        "car_type_id": car_type_id,
        "car_type": _text(car_type) or "",
    }


def _items(c: Any, pk: int) -> list[dict[str, Any]]:
    c.execute(
        "SELECT DESCRIPTION, QUANTITY, NOTE, NOTE2, IS_CHECKED FROM SERVCARD_ACT WHERE SERVCARD_IDENT = %s "
        "ORDER BY DESCRIPTION",
        [pk],
    )
    return [
        {
            "name": _text(name) or "",
            "qty": float(qty or 0),
            "note": _text(note) or "",
            "note2": _text(note2) or "",
            "checked": bool(checked),
        }
        for name, qty, note, note2, checked in c.fetchall()
    ]


def _image_type(data: bytes) -> str | None:
    return next((mime for magic, mime in IMAGE_TYPES.items() if data.startswith(magic)), None)


def _blob(value: Any) -> bytes:
    """A BLOB as the driver returns it: bytes, or a reader for a large one."""
    if value is None:
        return b""
    return bytes(value.read() if hasattr(value, "read") else value)


def _picture(value: Any) -> str | None:
    """A stored picture as a data: URL the browser shows; None when there is none (or it is not an image we know)."""
    data = _blob(value)
    if not data:
        return None
    mime = _image_type(data)
    if mime is None:
        log.warning("SERVCARD_OTHERINFO holds a picture of an unknown format (%d bytes); not shown.", len(data))
        return None
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _other(c: Any, pk: int) -> dict[str, Any]:
    c.execute("SELECT ACT_DATE, NOTE, PIC1, PIC2 FROM SERVCARD_OTHERINFO WHERE SERVCARD_IDENT = %s", [pk])
    row = c.fetchone()
    if row is None:
        return {"date": "", "note": "", "front": None, "side": None}
    when, note, front, side = row
    day = when.date() if isinstance(when, datetime) else when
    return {
        "date": day.isoformat() if isinstance(day, date) else "",
        "note": _text(note) or "",
        "front": _picture(front),
        "side": _picture(side),
    }


def load(pk: int, kind: int = AGGREGATE) -> dict[str, Any] | None:
    """The act of a card: its items, "Бусад мэдээлэл", whether it is approved and the car type; None without a card."""
    with connection.cursor() as c:
        card = _card(c, pk, kind)
        if card is None:
            return None
        return {
            "card_id": pk,
            "car_type_id": card["car_type_id"],
            "car_type": card["car_type"],
            "accepted": card["accepted"],
            "locked": card["accepted"] or card["finished"],
            "items": _items(c, pk),
            "other": _other(c, pk),
        }


def template(pk: int, kind: int = AGGREGATE) -> list[str] | None:
    """The usual items (CAR_TEMPLATE) of the card's car type; None when there is no such card."""
    with connection.cursor() as c:
        card = _card(c, pk, kind)
        if card is None:
            return None
        if card["car_type_id"] is None:
            return []
        c.execute(
            "SELECT DESCRIPTION FROM CAR_TEMPLATE WHERE CARTYPE_IDENT = %s ORDER BY DESCRIPTION", [card["car_type_id"]]
        )
        return [_text(r[0]) for r in c.fetchall() if _text(r[0])]


def _note(item: dict[str, Any], key: str, label: str, n: int) -> str:
    text = str(item.get(key) or "").strip()
    if len(text) > NOTE_MAX:
        raise QuoteError(f"{n}-р мөр: {label} {NOTE_MAX} тэмдэгтээс урт байна.")
    return text


def parse(body: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The items of a save request, checked: a name (once per act), a quantity of 0 or more, two notes, a check mark.

    None when the request leaves the items as they are (no "items" key).
    """
    if "items" not in body:
        return None
    raw = body.get("items")
    if not isinstance(raw, list):
        raise QuoteError("Хүлээлцэх зүйлсийн жагсаалт (items) байх ёстой.")
    if len(raw) > MAX_ITEMS:
        raise QuoteError(f"Хүлээлцэх зүйл {MAX_ITEMS}-аас олон байж болохгүй.")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise QuoteError(f"{n}-р мөр буруу байна.")
        name = " ".join(str(item.get("name") or "").split())
        if not name:
            raise QuoteError(f"{n}-р мөр: хүлээлцсэн зүйлийн нэрийг оруулна уу.")
        if len(name) > NAME_MAX:
            raise QuoteError(f"{n}-р мөр: нэр {NAME_MAX} тэмдэгтээс урт байна.")
        if name.casefold() in seen:
            raise QuoteError(f"«{name}» давхардсан байна: нэг зүйлийг нэг л удаа бичнэ.")
        seen.add(name.casefold())
        q = item.get("qty", 1)  # an item without a count is one piece
        try:
            qty = float(q) if q not in (None, "") else 0.0
        except (TypeError, ValueError) as e:
            raise QuoteError(f"{n}-р мөр: тоо ширхэгт тоо оруулна уу.") from e
        if not 0 <= qty <= QTY_MAX:
            raise QuoteError(f"{n}-р мөр: тоо ширхэг 0–{QTY_MAX:,} хооронд байх ёстой.")
        out.append(
            {
                "name": name,
                "qty": qty,
                "note": _note(item, "note", "тайлбар #1", n),
                "note2": _note(item, "note2", "тайлбар #2", n),
                "checked": bool(item.get("checked")),
            }
        )
    return out


def _image(value: Any, label: str) -> bytes | None:
    """A picture sent as a data: URL -> its bytes, checked; None (or "") removes the picture."""
    if value in (None, ""):
        return None
    m = DATA_URL.fullmatch(value) if isinstance(value, str) else None
    if m is None:
        raise QuoteError(f"{label}: зураг (JPEG, PNG, GIF, BMP) байх ёстой.")
    try:
        data = base64.b64decode(m.group(2))
    except (binascii.Error, ValueError) as e:
        raise QuoteError(f"{label}: зургийг уншиж чадсангүй.") from e
    if _image_type(data) is None:
        raise QuoteError(f"{label}: зураг (JPEG, PNG, GIF, BMP) байх ёстой.")
    if len(data) > IMAGE_MAX:
        raise QuoteError(f"{label}: зураг {IMAGE_MAX // 1024} KB-аас том байна.")
    return data


def parse_other(body: dict[str, Any]) -> dict[str, Any]:
    """The "Бусад мэдээлэл" fields a save request changes (only the keys it sends), checked, by column."""
    raw = body.get("other")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise QuoteError("Бусад мэдээлэл (other) буруу байна.")
    out: dict[str, Any] = {}
    if "date" in raw:
        text = str(raw["date"] or "").strip()[:10]
        try:
            out["ACT_DATE"] = datetime.combine(date.fromisoformat(text), datetime.min.time()) if text else None
        except ValueError as e:
            raise QuoteError("Огноо YYYY-MM-DD хэлбэртэй байх ёстой.") from e
    if "note" in raw:
        note = str(raw["note"] or "").strip()
        if len(note) > OTHER_NOTE_MAX:
            raise QuoteError(f"Бусад: {OTHER_NOTE_MAX} тэмдэгтээс урт байна.")
        out["NOTE"] = note
    if "front" in raw:
        out["PIC1"] = _image(raw["front"], "Урдаас харсан байдал")
    if "side" in raw:
        out["PIC2"] = _image(raw["side"], "Хажуугаас харсан байдал")
    return out


def _editable(c: Any, pk: int, kind: int) -> dict[str, Any] | None:
    card = _card(c, pk, kind)
    if card is None:
        return None
    if card["finished"]:
        raise RepairLocked(DB_MESSAGES["SERVCARD_CANNOTEDIT"])
    if card["accepted"]:
        raise RepairLocked(ACCEPTED_MESSAGE)
    return card


def save(
    pk: int, items: list[dict[str, Any]] | None, other: dict[str, Any] | None = None, kind: int = AGGREGATE
) -> bool:
    """Rewrite the act's items (None = keep them) and the "Бусад мэдээлэл" columns in `other` (parse_other).

    False when there is no such card. Refused once the card is finished or the act approved.
    """
    with connection.cursor() as c:
        card = _editable(c, pk, kind)
        if card is None:
            return False
        if other:
            cols = list(other)  # column names from parse_other only, never request text
            c.execute(
                f"UPDATE OR INSERT INTO SERVCARD_OTHERINFO (SERVCARD_IDENT, {', '.join(cols)}) "
                f"VALUES (%s{', %s' * len(cols)}) MATCHING (SERVCARD_IDENT)",
                [pk, *other.values()],
            )
        if items is None:
            return True
        if card["car_type_id"] is None:  # SERVCARD_ACT is keyed by the car type too
            raise QuoteError(NO_CAR_TYPE)
        c.execute("DELETE FROM SERVCARD_ACT WHERE SERVCARD_IDENT = %s", [pk])
        for item in items:
            c.execute(
                "INSERT INTO SERVCARD_ACT "
                "(SERVCARD_IDENT, CARTYPE_IDENT, DESCRIPTION, QUANTITY, NOTE, NOTE2, IS_CHECKED) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [pk, card["car_type_id"], item["name"], item["qty"], item["note"], item["note2"], int(item["checked"])],
            )
    return True


def accept(pk: int, kind: int = AGGREGATE) -> bool:
    """Approve the act (Батлах): it must list at least one item. False when there is no such card."""
    with connection.cursor() as c:
        card = _editable(c, pk, kind)
        if card is None:
            return False
        c.execute("SELECT COUNT(*) FROM SERVCARD_ACT WHERE SERVCARD_IDENT = %s", [pk])
        if not c.fetchone()[0]:
            raise QuoteError("Батлахын өмнө хүлээлцэх зүйлсийг бичиж хадгална уу.")
        c.execute("UPDATE SERVCARDS SET TMPLT_ACCEPTED = 1 WHERE SERVCARD_ID = %s", [pk])
    return True
