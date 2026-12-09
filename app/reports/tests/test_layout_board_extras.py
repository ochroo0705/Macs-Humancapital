"""Board cards show the next shown columns as label: value lines, formatted as the cards view formats them."""

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from reports import layouts as layouts_mod
from reports.filters import Filters
from reports.layouts import LayoutSpec
from reports.registry import REPORTS
from reports.table import Table
from reports.types import Column, Report

TODAY = date(2026, 11, 7)
KEY = "board-extras-test"
PAGE = f"/reports/{KEY}/"

NAME = Column(key="name", label="Нэр", value=lambda r: r.name, kind="text")
DEPT = Column(key="dept", label="Хэлтэс", value=lambda r: r.dept, kind="text")
START = Column(key="start", label="Огноо", value=lambda r: r.start, kind="date")
PAY = Column(key="pay", label="Цалин", value=lambda r: r.pay, kind="number", numeric=True, money=True)
ROOM = Column(key="room", label="Өрөө", value=lambda r: r.room, kind="text")


def _row(name: str, dept: str, start: date | None = None, pay: object = 0, room: str = "A1") -> Any:
    return SimpleNamespace(name=name, dept=dept, start=start, pay=pay, room=room)


def _table(rows: list[Any], columns: list[Column], by: Column | None = DEPT) -> Table:
    spec = LayoutSpec(layout="board", by=by, by2=None, value=(None, "count"), chart="bar", month=date(2026, 11, 1))
    return Table(columns=columns, groups=[], count=len(rows), filters=Filters(), rows=rows, spec=spec)


def test_board_item_has_two_extras() -> None:
    assert layouts_mod.BOARD_EXTRAS == 2
    rows = [_row("Бат", "Санхүү", start=date(2026, 3, 15), pay=2500000)]
    columns = [NAME, DEPT, START, PAY, ROOM]  # title Нэр, subtitle Хэлтэс, then 3 more: only 2 are extras
    board = layouts_mod.build_board(_table(rows, columns), _table(rows, columns).spec, (), TODAY)
    item = board.lanes[0].items[0]
    assert len(item.extras) == 2
    assert [label for label, _value, _money in item.extras] == ["Огноо", "Цалин"]


def test_extras_skip_title_and_subtitle_columns() -> None:
    rows = [_row("Бат", "Санхүү", start=date(2026, 3, 15), pay=900)]
    columns = [START, NAME, DEPT, PAY]  # title is Нэр and subtitle Хэлтэс, even though they are not the first columns
    board = layouts_mod.build_board(_table(rows, columns), _table(rows, columns).spec, (), TODAY)
    item = board.lanes[0].items[0]
    assert item.title == "Бат"
    assert item.subtitle == "Санхүү"
    assert [label for label, _value, _money in item.extras] == ["Огноо", "Цалин"]


@pytest.fixture
def board_report(monkeypatch: pytest.MonkeyPatch) -> Report:
    rows = [
        _row("Бат", "Санхүү", start=date(2026, 3, 15), pay=2500000),
        _row("Дорж", "Ачаа", start=None, pay=0),
    ]
    report = Report(
        key=KEY,
        title="Board extras",
        filters=(),
        columns=(NAME, DEPT, START, PAY),
        default_columns=("name", "dept", "start", "pay"),
        rows=lambda user, filters: rows,
        group_options=("dept",),
        layouts=("board", "cards"),
    )
    monkeypatch.setitem(REPORTS, KEY, report)
    return report


# The cards batch for one card with a money and a date extra, exactly as the inline loop rendered it before the
# partial _extras.html existed. The last extras line is followed by "\n    \n  </div>": a final newline in the partial
# would add a line break there, so this string must match character for character.
EXPECTED_CARDS_BATCH = "\n".join(
    [
        "",
        "",
        '<article class="relative flex gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm ">',
        "  ",
        '  <div class="flex min-w-0 flex-1 flex-col gap-1">',
        '    <h2 class="line-clamp-2 font-semibold text-slate-900">Бат</h2>',
        '    <p class="line-clamp-2 text-slate-500">Санхүү</p>',
        "    ",
        '    <p class="text-slate-700"><span class="text-slate-500">Цалин:</span> 2,500,000₮</p>',
        "    ",
        '    <p class="text-slate-700"><span class="text-slate-500">Огноо:</span> 2026-03-15</p>',
        "    ",
        "  </div>",
        "</article>",
        "",
        "",
        "",
    ]
)


