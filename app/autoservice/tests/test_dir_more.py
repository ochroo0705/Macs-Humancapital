"""Лавлах windows against the desktop: works fields (WS_works.pas), mechanics (emp_autoservice.pas) and the car
templates (car_ref.pas). No database."""

from decimal import Decimal

import pytest

from autoservice import dir_edit, dir_more, rights


def test_works_fields_as_the_desktop_grid() -> None:
    data = dir_edit.parse(
        "works",
        {
            "name": "Тос солих",
            "price": "15000",
            "kind": 4,
            "people_time": "1.5",
            "is_other": True,
            "service_code_id": 7,
        },
        partial=False,
    )
    assert data["WORK_TYPE"] == 4  # «Бусад» is stored as 4, not left empty
    assert data["PEOPLE_TIME"] == Decimal("1.5")
    assert data["IS_OTHER"] == "yes"
    assert data["SERVICEITEM_CIDENT"] == 7
    blank = dir_edit.parse("works", {"name": "x", "price": 1}, partial=False)
    assert blank["IS_OTHER"] == "no" and blank["PEOPLE_TIME"] == 0  # NOT NULL columns
    assert "COST" not in blank  # «Үнэлгээ» is a hidden column of the desktop grid


def test_work_type_carries_a_national_code() -> None:
    assert dir_edit.parse("work-types", {"name": "Мотор", "service_code_id": "12"}, partial=False) == {
        "DESCRIPTION": "Мотор",
        "SERVICEITEM_CIDENT": 12,
    }


def test_works_rights_are_all_only() -> None:
    assert rights.permissions("all")["works_write"]
    for code in ("g", "n1", "ai", "tm", "j"):
        assert not rights.permissions(code)["works_write"]


@pytest.mark.parametrize(
    ("code", "view", "edit"),
    [("g", True, True), ("n1", True, True), ("n2", True, True), ("j", True, False), ("ai", False, False)],
)
def test_mechanics_rights(code: str, view: bool, edit: bool) -> None:
    assert rights.permissions(code)["mechanics"] == {"view": view, "edit": edit}


def test_mechanic_ids() -> None:
    assert dir_more.parse_ids({"employee_ids": [3, "3", 5]}) == [3, 5]
    for bad in ({}, {"employee_ids": []}, {"employee_ids": ["x"]}, {"employee_ids": [0]}):
        with pytest.raises(dir_more.DirError):
            dir_more.parse_ids(bad)


def test_template_input() -> None:
    with pytest.raises(dir_more.DirError, match="Машины ангиллаа сонгоно уу"):
        dir_more.add_template({"name": "Дугуй"})
    with pytest.raises(dir_more.DirError, match="заавал"):
        dir_more.add_template({"car_type_id": 1, "name": " "})
    with pytest.raises(dir_more.DirError, match="хэт урт"):
        dir_more.add_template({"car_type_id": 1, "name": "x" * 51})
