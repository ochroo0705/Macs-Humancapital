"""Diagnosis templates and reports (diagnosis.py, diagnosis_seed.py, views_diagnosis.py): schema and answer checks,
the severity, the seeded system templates, and the routes, without a database."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from django.test import Client

from autoservice import diagnosis, diagnosis_seed, tokens

AUTH = {"HTTP_AUTHORIZATION": f"Bearer {tokens.issue('dashnyam', 'gic')[0]}"}
SQL = Path(__file__).resolve().parents[3] / "db" / "schema" / "macs_diagnosis_fb.sql"

SCHEMA = diagnosis.validate_schema(
    {
        "sections": [
            {
                "title": "Тос",
                "items": [
                    {"label": "Хөдөлгүүрийн тос", "type": "check", "required": True},
                    {
                        "label": "Хайрцаг",
                        "type": "select",
                        "options": [{"label": "Хэвийн", "level": "ok"}, {"label": "Гэмтэлтэй", "level": "warn"}],
                    },
                ],
            },
            {
                "title": "Дугуй",
                "items": [
                    {"label": "Хээний гүн", "type": "number", "unit": "мм"},
                    {"label": "Нөөц дугуй", "type": "yesno"},
                    {"label": "Тэмдэглэл", "type": "text"},
                ],
            },
        ]
    }
)


def test_schema_gets_ids_and_keeps_units_and_levels() -> None:
    ids = [it["id"] for it in diagnosis.items_of(SCHEMA)]
    assert ids == ["s1i1", "s1i2", "s2i1", "s2i2", "s2i3"]
    sel = diagnosis.items_of(SCHEMA)[1]
    assert sel["options"] == [
        {"id": "o1", "label": "Хэвийн", "level": "ok"},
        {"id": "o2", "label": "Гэмтэлтэй", "level": "warn"},
    ]
    assert diagnosis.items_of(SCHEMA)[2]["unit"] == "мм"


def test_duplicate_ids_are_made_unique() -> None:
    s = diagnosis.validate_schema(
        {"sections": [{"id": "a", "title": "A", "items": [{"id": "x", "label": "1"}, {"id": "x", "label": "2"}]}]}
    )
    assert len({it["id"] for it in diagnosis.items_of(s)}) == 2


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"sections": []},
        {"sections": [{"title": "", "items": [{"label": "a"}]}]},
        {"sections": [{"title": "A", "items": []}]},
        {"sections": [{"title": "A", "items": [{"label": "a", "type": "photo"}]}]},
        {"sections": [{"title": "A", "items": [{"label": "a", "type": "select", "options": ["one"]}]}]},
    ],
)
def test_bad_schemas_are_refused(raw: Any) -> None:
    with pytest.raises(diagnosis.DiagError):
        diagnosis.validate_schema(raw)


def test_answers_are_checked_by_type() -> None:
    a = diagnosis.validate_answers(
        SCHEMA,
        {
            "s1i1": {"value": "warn", "note": "бага зэрэг бохир"},
            "s1i2": "o1",
            "s2i1": "6,5",
            "s2i2": {"value": "true"},
            "s2i3": {"value": ""},
            "unknown": {"value": 1},
        },
        require=False,
    )
    assert a == {
        "s1i1": {"value": "warn", "note": "бага зэрэг бохир"},
        "s1i2": {"value": "o1", "note": None},
        "s2i1": {"value": 6.5, "note": None},
        "s2i2": {"value": True, "note": None},
    }


@pytest.mark.parametrize("answers", [{"s1i1": "maybe"}, {"s1i2": "o9"}, {"s2i1": "зургаа"}, {"s2i2": "магадгүй"}])
def test_bad_answers_are_refused(answers: dict[str, Any]) -> None:
    with pytest.raises(diagnosis.DiagError):
        diagnosis.validate_answers(SCHEMA, answers, require=False)


def test_finishing_needs_the_required_items() -> None:
    assert diagnosis.validate_answers(SCHEMA, {}, require=False) == {}
    with pytest.raises(diagnosis.DiagError, match="Хөдөлгүүрийн тос"):
        diagnosis.validate_answers(SCHEMA, {"s1i1": {"note": "тэмдэглэл л бий"}}, require=True)
    assert diagnosis.validate_answers(SCHEMA, {"s1i1": "ok"}, require=True)["s1i1"]["value"] == "ok"


def test_severity_follows_the_worst_answer() -> None:
    assert diagnosis.auto_severity(SCHEMA, {}) == "good"
    assert diagnosis.auto_severity(SCHEMA, {"s1i1": {"value": "ok"}, "s1i2": {"value": "o2"}}) == "warn"
    assert diagnosis.auto_severity(SCHEMA, {"s1i1": {"value": "bad"}, "s1i2": {"value": "o2"}}) == "bad"
    assert diagnosis.progress(SCHEMA, {"s1i1": {"value": "ok"}, "s2i3": {"value": None, "note": "x"}}) == {
        "answered": 1,
        "total": 5,
    }


def test_system_templates_are_valid_and_unchanged_by_validation() -> None:
    for _name, kind, _desc, schema in diagnosis_seed.TEMPLATES:
        assert kind in diagnosis.KINDS
        assert diagnosis.validate_schema(schema) == schema  # stable ids: validation changes nothing


def test_sql_seed_is_in_step_with_the_python_templates() -> None:
    text = SQL.read_text(encoding="utf-8")
    block = text.split("-- SEED BEGIN\n", 1)[1].split("-- SEED END", 1)[0]
    assert block.strip() == diagnosis_seed.seed_sql().strip(), "run: python app/autoservice/diagnosis_seed.py --sql"
    bodies = re.findall(r"^  '(\{.*\})',$", block, flags=re.M)
    assert [json.loads(b.replace("''", "'")) for b in bodies] == [t[3] for t in diagnosis_seed.TEMPLATES]


@pytest.mark.parametrize(
    "url", ["/api/autoservice/diag/templates", "/api/autoservice/diag/reports", "/api/autoservice/diag/reports/1"]
)
def test_routes_need_a_token(url: str) -> None:
    assert Client().get(url).status_code == 401


def test_report_list_checks_its_filters() -> None:
    assert Client().get("/api/autoservice/diag/reports?from=x", **AUTH).status_code == 400
    assert Client().get("/api/autoservice/diag/reports?severity=terrible", **AUTH).status_code == 400
