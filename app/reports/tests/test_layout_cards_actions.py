"""Contact actions on a card: an e-mail or phone column's value becomes a mailto: or tel: link above the card's title
overlay, only for text that passes the pattern, and never for a column the viewer may not see."""

from datetime import date
from types import SimpleNamespace
from typing import Any

from reports import layouts as layouts_mod
from reports.filters import Filters
from reports.layouts import LayoutSpec
from reports.table import Table
from reports.types import Column, Report

TODAY = date(2026, 11, 7)
KEY = "card-actions-test"
PAGE = f"/reports/{KEY}/"
PERSONAL = "macs.view_personal"
LINK_CLASS = 'class="relative z-10 text-violet-700 hover:underline"'

NAME = Column(key="name", label="Нэр", value=lambda r: r.name, kind="text", href=lambda r: "/employees/7/")
DEPT = Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text")
EMAIL = Column(key="email", label="И-мэйл", value=lambda r: r.email, kind="text", action="mailto")
WORK = Column(key="work", label="Ажлын утас", value=lambda r: r.work, kind="text", action="tel")
PRIVATE = Column(
    key="private", label="Хувийн утас", value=lambda r: r.private, kind="text", action="tel", needs=PERSONAL
)
ROOM = Column(key="room", label="Өрөө", value=lambda r: r.room, kind="text")
COLUMNS = [NAME, DEPT, EMAIL, WORK]


def _row(
    email: object = "a@b.mn",
    work: object = "+976 9911-2233",
    private: object = "+976 8800-1122",
    room: str = "A1",
) -> Any:
    return SimpleNamespace(name="Бат", dept="Санхүү", email=email, work=work, private=private, room=room)


def _report(rows: list[Any], columns: tuple[Column, ...] = (NAME, DEPT, EMAIL, WORK, PRIVATE, ROOM)) -> Report:
    return Report(
        key=KEY,
        title="Card actions",
        filters=(),
        columns=columns,
        default_columns=tuple(c.key for c in columns),
        rows=lambda user, filters: rows,
        group_options=("dept",),
        layouts=("board", "cards"),
    )


def _table(rows: list[Any], columns: list[Column]) -> Table:
    spec = LayoutSpec(layout="board", by=None, by2=None, value=(None, "count"), chart="bar", month=date(2026, 11, 1))
    return Table(columns=columns, groups=[], count=len(rows), filters=Filters(), rows=rows, spec=spec)


def _links(email: object, work: object) -> tuple[str, ...]:
    """The links of one card whose extras are the e-mail and the work phone (four extras are allowed)."""
    rows = [_row(email=email, work=work)]
    items = layouts_mod.make_items(_table(rows, COLUMNS), rows, (), TODAY, extras=4)
    return items[0].links


def test_blank_value_gets_no_link() -> None:
    assert _links("", "") == ("", "")
    assert _links("   ", "   ") == ("", "")
    assert _links(None, None) == ("", "")


