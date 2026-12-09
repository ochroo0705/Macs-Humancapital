"""Personal tab rows: per-row add, edit and delete on the production tables (spec §4-§6)."""

from typing import Any

import pytest
from macs.models import (
    AcademicDegree,
    Branch,
    City,
    ContactType,
    Country,
    Department,
    DisciplineType,
    District,
    DriverType,
    EducationLevel,
    FamilyRelation,
    ForeignLanguage,
    LanguageLevel,
    MaterialHelpType,
    Position,
    PresentType,
    SpecEduType,
    TalentKind,
)


from .conftest import named

pytestmark = pytest.mark.django_db


@pytest.fixture
def lists(db: None) -> dict[str, Any]:
    city = named(City, "Улаанбаатар")
    return {
        "relation": named(FamilyRelation, "Эцэг"),
        "edu_level": named(EducationLevel, "Бакалавр"),
        "grade": named(AcademicDegree, "Баклавр"),
        "country": named(Country, "Япон"),
        "talent": named(TalentKind, "Хөгжим"),
        "spec_edu": named(SpecEduType, "Жолооч"),
        "language": named(ForeignLanguage, "Англи"),
        "level": named(LanguageLevel, "Дунд"),
        "talent2": named(TalentKind, "Зураг"),
        "present": named(PresentType, "Шинэ жил"),
        "material_type": named(MaterialHelpType, "Эмчилгээ"),
        "discipline_type": named(DisciplineType, "Анхааруулга"),
        "driver_type": named(DriverType, "B ангилал"),
        "contact": named(ContactType, "Утас"),
        "city": city,
        "district": District.objects.get_or_create(name="Баянзүрх", city=city)[0],
        "branch": named(Branch, "Төв салбар"),
        "department": named(Department, "Санхүү"),
        "position": named(Position, "Нярав"),
    }


def values_for(kind: str, lists: dict[str, Any]) -> dict[str, Any]:
    """A valid POST for one add form."""
    return {
        "before_work": {
            "worked_place": "Анод ХХК",
            "start_text": "2019 оны 3-р сар",
            "end_text": "2021 оны 6-р сар",
            "profession": "Нягтлан",
            "shaltgaan": "Өөрийн хүсэлт",
            "start_year": "2019",
            "end_year": "2021",
        },
        "relative": {
            "given_name": "Дорж",
            "father_name": "Бат",
            "phone": "99112233",
            "description": "Эхнэр",
            "branch": lists["branch"].pk,
            "department": lists["department"].pk,
            "position": lists["position"].pk,
        },
        "family": {
            "relation": lists["relation"].pk,
            "given_name": "Дорж",
            "surname": "Бат",
            "birth_date": "1960-01-02",
            "job": "",
            "phone": "99112233",
        },
        "education": {
            "org_name": "МУИС",
            "start_year": "2005",
            "end_year": "2009",
            "edu_level": lists["edu_level"].pk,
            "grade": lists["grade"].pk,
            "country": lists["country"].pk,
        },
        "talent": {"talent": lists["talent"].pk, "trained_year": "2010", "description": "Гитар"},
        "material_help": {
            "material_type": lists["material_type"].pk,
            "amount": "1,250,000",
            "help_date": "2026-01-15",
            "description": "Эмнэлгийн зардал",
        },
        "skill": {
            "description": "Excel ашиглах",
            "norm": "1.50",
            "department": lists["department"].pk,
            "sdate": "2026-01-15",
            "comment": "Туршилт",
        },
        "certificate": {
            "cert_type": lists["spec_edu"].pk,
            "org_edu": "МУИС",
            "profession": "Инженер",
            "certify_number": "C-100",
            "certify_date": "2010-01-02",
            "certify_year": "2011",
        },
        "training": {
            "tr_type": "1",
            "description": "Python курс",
            "start_year": "2024",
            "start_date": "2024-03-01",
            "days": "5",
            "amount": "250,000",
            "pay_type": "3",
            "training_center": "Мэдээллийн төв",
        },
        "language": {
            "language": lists["language"].pk,
            "understand_lvl": "Дунд",
            "speaking_lvl": "",
            "reading_lvl": "Дунд",
            "writing_lvl": "",
            "description": "Ярианы",
        },
        "gift": {
            "present_type": lists["present"].pk,
            "pdate": "2026-01-01",
            "given_year": "2026",
            "childqty": "2",
            "child_age": "5",
            "price": "50,000",
            "given": "on",
            "note": "Бэлэг",
        },
        "award": {
            "give_org": "Засгийн газар",
            "award_name": "Гавьяа медаль",
            "award_date": "2026-03-08",
            "description": "Жилийн үр дүн",
        },
        "discipline": {
            "from_discipline": "Санхүүгийн алба",
            "discipline_type": lists["discipline_type"].pk,
            "discipline_date": "2026-02-01",
            "description": "Хоцорсон",
            "discipline_sal_percent": "12.50",
            "discipline_enddate": "2026-05-01",
        },
        "complaint": {"cdate": "2026-02-01", "ctype": 1, "complaint_name": 2, "comment": "Хүлээн авалт"},
        "body": {
            "inserted_ognoo": "2026-02-01",
            "term_type": "Жилийн",
            "end_date": "2027-02-01",
            "own_letter": "Тийм",
            "ear": "Хэвийн",
            "dotor": "Хэвийн",
            "medrel": "Хэвийн",
            "setgel_medrel": "Хэвийн",
            "mes_zasal": "Хэвийн",
            "nud": "Хэвийн",
            "female": "Хэвийн",
            "rentgen": "Хэвийн",
            "skin": "Хэвийн",
            "conclusion": "Ажилд тохиромжтой",
            "sign": "Б.Болд",
        },
        "driver": {
            "driver_type": lists["driver_type"].pk,
            "number_driver": "1234567",
            "inserted_ognoo": "2026-03-01",
        },
        "army_rank": {"rank_date": "2025-06-01", "rank": "Ахлагч", "addition_r": "15.00"},
        "military": {
            "army_rank": "Ахлагч",
            "mil_rank": "Бэлтгэл-1",
            "study_type": "2 жил",
            "sacking_date": "2026-03-01",
            "sacking_reason": "Хугацаа дууссан",
        },
        "address": {"city": lists["city"].pk, "district": lists["district"].pk, "street": "БЗД 3-р хороо"},
        "contact": {"contact_type": lists["contact"].pk, "name": "Болд", "relative": "Ах", "value": "99887766"},
    }[kind]


CHANGES = {
    "before_work": {"worked_place": "Шинэ газар"},
    "relative": {"given_name": "Болд"},
    "family": {"given_name": "Болд"},
    "education": {"start_year": "2006", "org_name": "ШУТИС"},
    "talent": {"description": "Гитар хөгжим"},
    "skill": {"description": "Word ашиглах"},
    "material_help": {"description": "Шинэ тайлбар"},
    "award": {"award_name": "Шинэ шагнал"},
    "discipline": {"description": "Шинэ тайлбар"},
    "complaint": {"comment": "Шинэ тайлбар"},
    "body": {"conclusion": "Шинэ дүгнэлт"},
    "driver": {"number_driver": "7654321"},
    "military": {"army_rank": "Сержант"},
    "army_rank": {"rank": "Сержант"},
    "gift": {"note": "Шинэ бэлэг"},
    "address": {"street": "Шинэ гудамж"},
    "contact": {"name": "Болд Ах"},
    "certificate": {"org_edu": "ШУТИС"},
    "training": {"description": "Шинэ курс"},
    "language": {"description": "Шинэ тайлбар"},
}
