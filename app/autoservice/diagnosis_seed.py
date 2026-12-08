# ruff: noqa: S608 - writes the seed SQL file; the values are constants of this file, quoted by _lit
"""The system diagnosis templates (Системийн үндсэн оношилгооны загварууд).

They are inserted into DG_TEMPLATES by db/schema/macs_diagnosis_fb.sql (section 5). That section is generated from
this file, so change the templates here and run

    python app/autoservice/diagnosis_seed.py --sql

which rewrites the lines between "-- SEED BEGIN" and "-- SEED END". No Django needed. Item ids are s<section>i<item>;
keep them stable once reports exist (answers are keyed by them, and reports keep their own copy anyway).
"""

import json
import sys
from pathlib import Path
from typing import Any

CHECK = "check"  # Хэвийн / Анхаарах / Солих


def _pos(*pairs: tuple[str, str]) -> dict[str, Any]:
    return {"positions": [{"id": i, "label": label} for i, label in pairs]}


# Байрлал: the item is answered once per position.
WHEELS = _pos(("FL", "Урд зүүн"), ("FR", "Урд баруун"), ("RL", "Хойд зүүн"), ("RR", "Хойд баруун"))
AXLES = _pos(("F", "Урд"), ("R", "Хойд"))
SIDES = _pos(("L", "Зүүн"), ("R", "Баруун"))


def _item(spec: tuple[Any, ...] | str) -> dict[str, Any]:
    """'label' = a check; (label, type, extra...) otherwise: "req", options [(label, level)], a unit, positions."""
    if isinstance(spec, str):
        return {"label": spec, "type": CHECK, "required": False}
    label, kind, *rest = spec
    item: dict[str, Any] = {"label": label, "type": kind, "required": False}
    for extra in rest:
        if extra == "req":
            item["required"] = True
        elif isinstance(extra, list):
            item["options"] = [
                {"id": f"o{i + 1}", "label": lab, **({"level": lvl} if lvl else {})}
                for i, (lab, lvl) in enumerate(extra)
            ]
        elif isinstance(extra, dict):
            item.update(extra)
        elif isinstance(extra, str):
            item["unit"] = extra
    return item


def _schema(sections: list[tuple[str, list[Any]]]) -> dict[str, Any]:
    out = []
    for si, (title, items) in enumerate(sections, 1):
        built = []
        for ii, spec in enumerate(items, 1):
            built.append({"id": f"s{si}i{ii}", **_item(spec)})
        out.append({"id": f"s{si}", "title": title, "items": built})
    return {"sections": out}


GENERAL = _schema(
    [
        (
            "Хүлээн авалт",
            [
                ("Хийгдэх ажлын захиалга", "text", "req"),
                ("Гадна биеийн гэмтэл", "select", [("Хэвийн", "ok"), ("Гэмтэлтэй", "warn")]),
                ("Шатахууны үлдэгдэл", "number", "л"),
                ("Үйлчлүүлэгчтэй ярилцсан байдал", "text"),
            ],
        ),
        (
            "Тос, шингэн",
            [
                ("Хөдөлгүүрийн тос", CHECK, "req"),
                ("Хурдны хайрцагны шингэн", CHECK, "req"),
                ("Хурдны хайрцагны төрөл", "select", [("DII", None), ("T4", None), ("WA", None), ("CVT", None)]),
                ("Хөргөлтийн шингэн", CHECK),
                ("Хөргөлтийн шингэний хэмжээ", "number", "л"),
                ("Тоормосны шингэн", CHECK),
                ("Жолооны гидравлик шингэн", CHECK),
                ("Тосны шүүлтүүрийн код/нэр", "text"),
            ],
        ),
        (
            "Хөдөлгүүр",
            [
                "Асалт",
                "Сул эргэлт, чимээ",
                "Тос, шингэн гоожилт",
                "Агаар шүүгч",
                "Оч асаах лаа",
                "Хөдөлгүүрийн дэр",
                "Оосор (ремень)",
                ("Алдааны код (OBD-II)", "text"),
            ],
        ),
        (
            "Тоормос",
            [
                ("Колодка", CHECK, AXLES),
                ("Диск", CHECK, AXLES),
                ("Колодкын зузаан", "number", "мм", WHEELS),
                "Гар тоормос",
            ],
        ),
        (
            "Явах эд анги",
            [
                ("Амортизатор", CHECK, WHEELS),
                ("Шаровой", CHECK, SIDES),
                ("Рулийн тяг, наконечник", CHECK, SIDES),
                "Резин втулка",
                ("Пыльник", CHECK, SIDES),
                ("Дугуйн холхивч", CHECK, WHEELS),
            ],
        ),
        (
            "Цахилгаан",
            [
                ("Аккумуляторын хүчдэл", "number", "В"),
                ("Генераторын цэнэглэлт", "number", "В"),
                "Гэрэл, дохио",
                "Агааржуулагч, халаагуур",
                "Самбарын анхааруулах гэрэл",
            ],
        ),
        (
            "Дугуй",
            [
                ("Хээний гүн", "number", "мм", WHEELS),
                ("Дугуйн даралт", CHECK, WHEELS),
                ("Дугуйн гадна байдал", CHECK, WHEELS),
                ("Нөөц дугуй байгаа", "yesno"),
            ],
        ),
    ]
)

POST_SERVICE = _schema(
    [
        (
            "Хийгдсэн ажил",
            [
                ("Хийгдсэн ажлын товч", "text", "req"),
                ("Сольсон сэлбэг, материал", "text"),
            ],
        ),
        (
            "Шалгалт",
            [
                ("Тос, шингэний түвшин", CHECK, "req"),
                ("Гоожилт", CHECK, "req"),
                ("Боолт, хавчаар чангалсан", "yesno", "req"),
                ("Самбарт алдааны гэрэл асаагүй", "yesno", "req"),
                ("Туршилтын жолоодлого", CHECK),
                ("Машин цэвэр хүлээлгэн өгсөн", "yesno"),
            ],
        ),
        (
            "Дараагийн үйлчилгээ",
            [
                ("Дараагийн тос солих гүйлт", "number", "км"),
                ("Үйлчлүүлэгчид өгөх зөвлөмж", "text"),
            ],
        ),
    ]
)

PRE_PURCHASE = _schema(
    [
        (
            "Бичиг баримт",
            [
                ("VIN, арлын дугаар тохирсон", "yesno", "req"),
                ("Гүйлт", "number", "км", "req"),
                ("Үйлдвэрлэсэн он", "number"),
            ],
        ),
        (
            "Кузов",
            [
                "Будаг",
                "Зэврэлт",
                ("Осолд орсон шинж", "select", [("Үгүй", "ok"), ("Сэжигтэй", "warn"), ("Тийм", "bad")]),
                "Шил, толь",
            ],
        ),
        (
            "Хөдөлгүүр, хурдны хайрцаг",
            [
                "Асалт, сул эргэлт",
                "Утаа",
                "Тос, шингэн гоожилт",
                "Хурдны хайрцагны шилжилт",
                ("Алдааны код (OBD-II)", "text"),
            ],
        ),
        (
            "Явах эд анги, тоормос",
            [
                "Явах эд анги",
                ("Тоормос", CHECK, AXLES),
                ("Дугуй", CHECK, WHEELS),
            ],
        ),
        (
            "Салон, цахилгаан",
            [
                "Суудал, бүрээс",
                "Агааржуулагч, халаагуур",
                "Цахилгаан тоноглол",
            ],
        ),
        (
            "Туршилт",
            [
                ("Туршилтын жолоодлого", CHECK, "req"),
                ("Нэмэлт тэмдэглэл", "text"),
            ],
        ),
    ]
)

# (name, kind, description, schema)
TEMPLATES: list[tuple[str, str, str, dict[str, Any]]] = [
    (
        "Автомашины ерөнхий оношилгоо",
        "general",
        "Хүлээн авалт, тос шингэн, хөдөлгүүр, тоормос, явах эд анги, цахилгаан, дугуй.",
        GENERAL,
    ),
    (
        "Үйлчилгээний дараах шалгалт",
        "post_service",
        "Засвар, үйлчилгээ дууссаны дараа машин хүлээлгэн өгөхийн өмнөх шалгалт.",
        POST_SERVICE,
    ),
    (
        "Худалдан авахын өмнөх үзлэг",
        "pre_purchase",
        "Машин худалдан авахын өмнө бичиг баримт, кузов, техникийн байдлыг шалгах.",
        PRE_PURCHASE,
    ),
]


def _lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def seed_sql() -> str:
    lines = []
    for i, (name, kind, desc, schema) in enumerate(TEMPLATES):
        body = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        lines.append(
            "INSERT INTO DG_TEMPLATES (NAME, KIND, DESCRIPTION, SCHEMA_JSON, IS_SYSTEM, SORT_NO, REG_USER) VALUES ("
            f"{_lit(name)}, {_lit(kind)}, {_lit(desc)},\n  {_lit(body)},\n  TRUE, {i}, 'system');"
        )
    return "\n".join(lines)


def write_sql(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    head, _, rest = text.partition("-- SEED BEGIN\n")
    _, _, tail = rest.partition("-- SEED END\n")
    path.write_text(f"{head}-- SEED BEGIN\n{seed_sql()}\n-- SEED END\n{tail}", encoding="utf-8", newline="\n")


if __name__ == "__main__" and "--sql" in sys.argv:
    write_sql(Path(__file__).resolve().parents[2] / "db" / "schema" / "macs_diagnosis_fb.sql")
