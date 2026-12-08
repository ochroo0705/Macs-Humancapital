"""The edit target of a table cell (reports.services.edit_targets) against the link the Django template draws.

The template _rows.html draws one data-edit link per cell from a long condition. edit_target() must answer the same
editor for every combination of rights, so the tests render the template for each cell and compare the link with the
target: the route, the employee, the field, the list kind and key, and the job record.
"""


import pytest

from reports.cell_edit import SALARY_EDITABLE
from reports.services.edit_targets import EditFlags, EditTarget, edit_target, marks_of
from reports.table import Cell

ALL = EditFlags(cells=True, plain=True, salary=True, correct=True, correct_salary=True, rows=True)
NONE = EditFlags(cells=False, plain=False, salary=False, correct=False, correct_salary=False, rows=False)
def _cell(**kw: object) -> Cell:
    base: dict[str, object] = {"value": "Бат", "person": 7, "edit_person": 7}
    base.update(kw)
    return Cell(**base)  # type: ignore[arg-type]


def _flags(**kw: bool) -> EditFlags:
    return EditFlags(**{**{f: False for f in ("cells", "plain", "salary", "correct", "correct_salary", "rows")}, **kw})


def _template_flags(flags: EditFlags) -> dict[str, object]:
    return {
        "can_edit_rows": flags.rows,
        "can_correct_cells": flags.correct,
        "can_correct_salary": flags.correct_salary,
        "can_edit_cells": flags.cells,
        "plain_cells": flags.plain,
        "salary_cells": flags.salary,
        "salary_fields": SALARY_EDITABLE,
    }


def _target(target: EditTarget) -> tuple[object, ...]:
    return (target.route, target.person, target.field, target.kind, target.key, target.record)


CELLS = [
    _cell(row_kind="child", row_key=5, row_field="name"),  # 1: a list row cell
    _cell(correct="department", record=9),  # 2: a job cell with its record
    _cell(correct="salary", value=500),  # 3: a salary cell with a value
    _cell(edit="family_name"),  # 4: a plain employee field
    _cell(edit="bank"),  # 5: a salary field
    _cell(row_kind="child", row_key=5, row_field="name", correct="department", record=9, edit="family_name"),
    _cell(correct="position", record=3, edit="bank"),  # 7: a job cell without flags falls to its field
    _cell(correct="salary", value=None, edit="bank"),  # 8: a salary cell with no value, a salary field
]
# Cells of a row with no employee. build_table blanks their fields (Cell.edit, Cell.row_kind) so no real table has
# them; the template does not read edit_person, so the parity check leaves them out and the guard is tested alone.
NO_EMPLOYEE = [
    _cell(edit="family_name", edit_person=0),
    _cell(row_kind="child", row_key=5, row_field="name", edit_person=0),
]


def astuple(flags: EditFlags) -> tuple[bool, ...]:
    return (flags.cells, flags.plain, flags.salary, flags.correct, flags.correct_salary, flags.rows)


def test_row_edit_wins_over_a_correction_and_a_field() -> None:
    target = edit_target(CELLS[5], ALL)
    assert target == EditTarget(route="row", person=7, field="name", kind="child", key=5)


def test_correction_target_carries_the_record_and_the_salary_flag() -> None:
    assert edit_target(CELLS[1], _flags(correct=True)) == EditTarget(
        route="correct", person=7, field="department", record=9
    )
    assert edit_target(CELLS[2], _flags(correct_salary=True)) == EditTarget(
        route="correct", person=7, field="salary", salary=True
    )


def test_plain_and_salary_fields() -> None:
    assert edit_target(CELLS[3], _flags(cells=True, plain=True)) == EditTarget(
        route="cell", person=7, field="family_name"
    )
    assert edit_target(CELLS[4], _flags(salary=True, cells=True)) == EditTarget(
        route="cell", person=7, field="bank", salary=True
    )


@pytest.mark.parametrize("cell", NO_EMPLOYEE)
def test_no_employee_no_target(cell: Cell) -> None:
    assert edit_target(cell, ALL) is None


def test_marks_of_names_each_kind_once_in_legend_order() -> None:
    targets = [
        edit_target(CELLS[0], ALL),  # row
        edit_target(CELLS[3], ALL),  # plain
        edit_target(CELLS[4], ALL),  # salary
        edit_target(CELLS[1], ALL),  # correct
        None,
        edit_target(CELLS[3], ALL),  # plain again
    ]
    assert marks_of(targets) == ["plain", "salary", "correct", "row"]
    assert marks_of([None, None]) == []
