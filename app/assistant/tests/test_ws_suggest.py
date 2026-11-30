"""The follow-up chips under the workspace chat (ws_suggest.py) and the plain-words conditions line (ws_plain.py)."""

from assistant.ws_plain import plain_conditions
from assistant.ws_suggest import AGE, BY_DEPARTMENT, CHART, MAX_CHIPS, STARTERS, YEARS_WORKED, suggestions

PEOPLE = "SELECT LAST_NAME, DEPARTMENT_NAME, BIRTH_DATE, HIRE_DATE FROM GOV_EMPLOYEES WHERE WORKING = 1"


def test_an_empty_tab_gets_the_starter_questions() -> None:
    assert suggestions("", "", False) == list(STARTERS)


def test_a_people_table_offers_age_years_and_department() -> None:
    chips = suggestions(PEOPLE, "", False)
    assert chips == [AGE, YEARS_WORKED, BY_DEPARTMENT]


def test_a_table_never_offers_what_it_already_has() -> None:
    sql = "SELECT LAST_NAME, BIRTH_DATE, 1 AS AGE FROM GOV_EMPLOYEES"
    assert AGE not in suggestions(sql, "", False)
    assert BY_DEPARTMENT not in suggestions(PEOPLE, "DEPARTMENT_NAME", False)


def test_a_grouped_table_without_a_chart_offers_one() -> None:
    assert CHART in suggestions(PEOPLE, "DEPARTMENT_NAME", False)
    assert CHART not in suggestions(PEOPLE, "DEPARTMENT_NAME", True)
    assert CHART not in suggestions(PEOPLE, "", False)


def test_chips_are_capped_and_unreadable_sql_is_safe() -> None:
    assert len(suggestions(PEOPLE, "DEPARTMENT_NAME", False)) <= MAX_CHIPS
    assert suggestions("not sql (", "", False) == []


def test_conditions_are_said_in_words_by_label() -> None:
    names = {"WORKING": "Ажиллаж байгаа", "BIRTH_DATE": "Төрсөн огноо", "DEPARTMENT_NAME": "Хэлтэс"}
    sql = (
        "SELECT A FROM GOV_EMPLOYEES WHERE WORKING = 1 AND NOT BIRTH_DATE IS NULL AND DEPARTMENT_NAME = 'Хууль' "
        "AND (A = 1 OR B = 2)"
    )
    assert plain_conditions(sql, names) == [
        "Ажиллаж байгаа",
        "«Төрсөн огноо» бүртгэлтэй",
        "«Хэлтэс» = Хууль",
        "1 нэмэлт нөхцөл",
    ]


def test_conditions_say_a_row_limit_and_survive_bad_sql() -> None:
    assert plain_conditions("SELECT FIRST 5 A FROM GOV_EMPLOYEES ORDER BY A", {}) == ["Эхний 5 мөр"]
    assert plain_conditions("garbage (", {}) == []
    assert plain_conditions("SELECT A FROM GOV_EMPLOYEES", {}) == []
    assert plain_conditions("SELECT A FROM V WHERE X > 1 OR Y > 2", {}) == ["Нэмэлт нөхцөл"]


def test_more_than_six_conditions_are_counted_in_one_line() -> None:
    sql = "SELECT A FROM V WHERE " + " AND ".join(f"C{i} = {i}" for i in range(8))  # noqa: S608
    lines = plain_conditions(sql, {})
    assert len(lines) == 7 and lines[-1] == "2 нэмэлт нөхцөл"
