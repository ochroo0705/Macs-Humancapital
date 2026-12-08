"""Online booking (bookings.py, views_bookings.py): the slot grid, what the screen may send, and the routes, without
a database."""

from datetime import date, datetime
from typing import Any

import pytest
from django.test import Client

from autoservice import bookings, tokens

AUTH = {"HTTP_AUTHORIZATION": f"Bearer {tokens.issue('dashnyam', 'gic')[0]}"}
DAY = date(2026, 12, 8)


def at(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return datetime(2026, 12, 8, int(h), int(m))


def starts(grid: list[bookings.Slot]) -> list[str]:
    return [s.start.strftime("%H:%M") for s in grid]


def test_grid_follows_the_step_and_fits_the_job_before_closing() -> None:
    grid = bookings.free_slots(DAY, [(540, 720)], 30, 2, 60, [])
    assert starts(grid) == ["09:00", "09:30", "10:00", "10:30", "11:00"]
    assert all(s.free for s in grid)


def test_lunch_break_splits_the_day() -> None:
    grid = bookings.free_slots(DAY, [(840, 960), (540, 780)], 60, 1, 60, [])
    assert starts(grid) == ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00"]


def test_capacity_counts_the_peak_of_overlapping_bookings() -> None:
    busy = [(at("10:00"), at("11:00")), (at("10:30"), at("11:30"))]
    grid = {s.start.strftime("%H:%M"): s for s in bookings.free_slots(DAY, [(540, 720)], 30, 2, 60, busy)}
    assert grid["09:00"].taken == 0 and grid["09:30"].taken == 1  # 09:30-10:30 meets only the first
    assert grid["10:00"].taken == 2 and not grid["10:00"].free  # both run 10:30-11:00
    assert grid["11:00"].taken == 1 and grid["11:00"].free


def test_back_to_back_bookings_do_not_overlap() -> None:
    busy = [(at("09:00"), at("10:00"))]
    grid = {s.start.strftime("%H:%M"): s for s in bookings.free_slots(DAY, [(540, 720)], 60, 1, 60, busy)}
    assert not grid["09:00"].free and grid["10:00"].free


def test_earliest_hides_past_starts() -> None:
    assert starts(bookings.free_slots(DAY, [(540, 720)], 60, 1, 60, [], earliest=at("10:15"))) == ["11:00"]


def test_parse_settings() -> None:
    cols, hours, offs = bookings.parse_settings(
        {
            "bookable": 1,
            "slot_minutes": "30",
            "fee_amount": "5 000",
            "hours": [{"wday": 1, "open": "14:00", "close": "18:00"}, {"wday": 1, "open": "09:00", "close": "13:00"}],
            "day_offs": [{"date": "2027-02-07", "note": "Цагаан сар"}],
        }
    )
    assert cols["BOOKABLE"] is True and cols["SLOT_MINUTES"] == 30 and str(cols["FEE_AMOUNT"]) == "5000.00"
    assert hours == [(1, 540, 780), (1, 840, 1080)]
    assert offs is not None and offs[0]["day"] == date(2027, 2, 7) and offs[0]["open"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"slot_minutes": 2},
        {"hours": [{"wday": 8, "open": "09:00", "close": "10:00"}]},
        {"hours": [{"wday": 1, "open": "10:00", "close": "09:00"}]},
        {"hours": [{"wday": 1, "open": "09:00", "close": "12:00"}, {"wday": 1, "open": "11:00", "close": "13:00"}]},
        {"day_offs": [{"date": "2027-02-07", "open": "10:00"}]},
        {"fee_amount": "-1"},
    ],
)
def test_bad_settings_are_refused(body: dict[str, Any]) -> None:
    with pytest.raises(bookings.BookingError):
        bookings.parse_settings(body)


def test_bays_are_numbered_and_checked() -> None:
    assert bookings.parse_bays({}) is None
    assert bookings.parse_bays({"bays": None}) == []
    bays = bookings.parse_bays(
        {
            "bays": [
                {"name": "Дугуйн талбар", "no": 3},
                {"name": " 1-р лифт ", "note": "4 тн"},
                {"name": "2-р лифт", "active": False},
            ]
        }
    )
    assert bays == [
        {"no": 1, "name": "1-р лифт", "note": "4 тн", "active": True},
        {"no": 2, "name": "2-р лифт", "note": None, "active": False},
        {"no": 3, "name": "Дугуйн талбар", "note": None, "active": True},
    ]


@pytest.mark.parametrize(
    "bays",
    [
        [{"name": ""}],
        [{"name": "A"}, {"name": "a"}],
        [{"name": "A", "no": 2}, {"name": "B", "no": 2}],
        [{"name": "A", "no": 0}],
        [{"name": str(i)} for i in range(101)],
        "1-р лифт",
    ],
)
def test_bad_bays_are_refused(bays: Any) -> None:
    with pytest.raises(bookings.BookingError):
        bookings.parse_bays({"bays": bays})


def test_only_allowed_status_moves() -> None:
    assert "done" not in bookings.NEXT["pending"]
    assert bookings.NEXT["cancelled"] == () and bookings.NEXT["done"] == ()
    assert set(bookings.ACTIVE) <= set(bookings.STATUSES)


def test_minutes_parsing() -> None:
    assert bookings.minute_of("09:30", "x") == 570 and bookings.hhmm(570) == "09:30"
    with pytest.raises(bookings.BookingError):
        bookings.minute_of("25:00", "x")


@pytest.mark.parametrize(
    "url", ["/api/autoservice/bookings", "/api/autoservice/bookings/branches", "/api/autoservice/bookings/settings/1"]
)
def test_routes_need_a_token(url: str) -> None:
    assert Client().get(url).status_code == 401


def test_slots_and_services_need_a_branch() -> None:
    assert Client().get("/api/autoservice/bookings/slots", **AUTH).status_code == 400
    assert Client().get("/api/autoservice/bookings/services", **AUTH).status_code == 400
