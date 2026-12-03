"""List service for the admin panel: list_page. Rights come from each model's ModelAdmin (adminpanel.rights). The
demo-request tests run only when the welcome app is installed (PUBLIC_WELCOME), like test_form_service.py."""

import datetime

import pytest
from accounts import roles
from accounts.models import User
from django.conf import settings
from django.contrib.auth.models import Group
from django.http import Http404
from leave.models import AnnualLeaveRule
from recruitment.models import RecruitmentSettings

from adminpanel.service import _cell_text, list_page

WELCOME_ON = "welcome" in settings.INSTALLED_APPS
if WELCOME_ON:
    from welcome.models import DemoRequest

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
needs_welcome = pytest.mark.skipif(not WELCOME_ON, reason="welcome app not installed (PUBLIC_WELCOME is off)")

# Measured with CaptureQueriesContext: list_page makes 2 queries (the count and the page) in both modes. The bound is
# that measured count plus 1.
MEASURED_QUERIES = 2


def _user(name: str, group: str | None = None, superuser: bool = False, staff: bool = True) -> User:
    user = User.objects.create_user(name, password=PASSWORD, is_superuser=superuser, is_staff=staff)
    if group is not None:
        user.groups.add(Group.objects.get_or_create(name=group)[0])
    return User.objects.get(pk=user.pk)  # fresh permission cache


@pytest.fixture
def superuser() -> User:
    return _user("adminpanel_list_super", superuser=True)


@pytest.fixture
def admin_user() -> User:
    return _user("adminpanel_list_admin", roles.ADMIN)


def _demo(name: str, organisation: str = "Org") -> "DemoRequest":
    return DemoRequest.objects.create(name=name, email=f"{name.lower()}@example.com", organisation=organisation)


def _request(name: str, email: str, organisation: str) -> "DemoRequest":
    return DemoRequest.objects.create(name=name, email=email, organisation=organisation)


def test_page_below_one_is_the_first_page(superuser: User) -> None:
    for i in range(60):
        AnnualLeaveRule.objects.create(
            effective_from=datetime.date(2000, 1, 1) + datetime.timedelta(days=i),
            base_days=15,
            base_days_minor_or_disabled=20,
            brackets=[],
        )
    for bad in (0, -3):
        body = list_page(superuser, "annual-leave-rule", page=bad)
        assert body["page"] == 1
        assert body["pages"] == 2
        assert len(body["rows"]) == 50


@needs_welcome
def test_demo_request_list_paging_and_order(superuser: User) -> None:
    for i in range(120):
        _demo(f"Person {i}")
    first = list_page(superuser, "demo-request", page=1)
    assert len(first["rows"]) == 50
    assert first["pages"] == 3
    assert first["total"] == 120
    assert first["page"] == 1
    newest = DemoRequest.objects.order_by("-pk").first()
    assert first["rows"][0]["id"] == newest.pk
    clamped = list_page(superuser, "demo-request", page=9)
    assert clamped["page"] == 3
    assert len(clamped["rows"]) == 20


@needs_welcome
def test_search_matches_name_case_insensitive(superuser: User) -> None:
    _demo("Anna", organisation="Acme Holdings")
    _demo("Bat", organisation="Other LLC")
    out = list_page(superuser, "demo-request", q="ACME")
    assert out["total"] == 1
    assert out["q"] == "ACME"
    assert out["searchable"] is True
    assert out["rows"][0]["cells"][1] == "Acme Holdings"


@needs_welcome
def test_search_is_or_across_name_email_and_organisation(superuser: User) -> None:
    by_name = _request("Nomad Kim", "kim@x.test", "Alpha LLC")
    by_email = _request("Pat Lane", "uniqueemail@mail.test", "Beta Co")
    by_org = _request("Lee Park", "lee@x.test", "Gamma Partners")
    _request("Other Person", "other@x.test", "Delta Ltd")
    for query, expected in (("nomad", by_name), ("uniqueemail", by_email), ("gamma", by_org)):
        out = list_page(superuser, "demo-request", q=query)
        assert out["total"] == 1, query
        assert out["rows"][0]["id"] == expected.pk, query


@needs_welcome
def test_search_cyrillic_lowercase_finds_uppercase_organisation(superuser: User) -> None:
    target = _request("Нэр", "cyr@example.com", "Өргөө ХХК")
    _request("Бусад", "other@example.com", "Бусад ХХК")
    out = list_page(superuser, "demo-request", q="өргөө")
    assert out["total"] == 1
    assert out["rows"][0]["id"] == target.pk
    assert out["rows"][0]["cells"][1] == "Өргөө ХХК"


@needs_welcome
def test_search_no_match_is_empty_not_error(superuser: User) -> None:
    _demo("Anna")
    out = list_page(superuser, "demo-request", q="zzz-nothing")
    assert out["rows"] == []
    assert out["total"] == 0
    assert out["pages"] == 1


def test_leave_rule_date_cell_and_columns(superuser: User) -> None:
    AnnualLeaveRule.objects.create(
        effective_from=datetime.date(2030, 1, 1),
        base_days=15,
        base_days_minor_or_disabled=20,
        brackets=[],
        min_continuous_part=10,
        eligibility_months=6,
    )
    out = list_page(superuser, "annual-leave-rule")
    assert [c["name"] for c in out["columns"]] == [
        "effective_from",
        "base_days",
        "min_continuous_part",
        "eligibility_months",
    ]
    assert out["columns"][0]["kind"] == "date"
    assert out["searchable"] is False
    newest = out["rows"][0]
    assert newest["cells"][0] == "2030-01-01"


def test_cell_text_for_boolean_choice_and_empty() -> None:
    assert _cell_text("checkbox", {}, True) == "Тийм"
    assert _cell_text("checkbox", {}, False) == "Үгүй"
    assert _cell_text("choice", {"sent": "Илгээсэн"}, "sent") == "Илгээсэн"
    assert _cell_text("text", {}, None) == ""


@needs_welcome
def test_demo_request_choice_cell_shows_label(superuser: User) -> None:
    _demo("Anna")
    out = list_page(superuser, "demo-request")
    names = [c["name"] for c in out["columns"]]
    cells = out["rows"][0]["cells"]
    assert cells[names.index("mail_status")] == "Хүлээгдэж буй"


@needs_welcome
def test_can_add_false_for_demo_request_and_singleton_with_row(superuser: User, admin_user: User) -> None:
    _demo("Anna")
    assert list_page(superuser, "demo-request")["can_add"] is False
    assert list_page(superuser, "demo-request")["can_change"] is False
    assert list_page(admin_user, "recruitment-settings")["can_add"] is True
    RecruitmentSettings.get()
    assert list_page(admin_user, "recruitment-settings")["can_add"] is False


@needs_welcome
def test_searchable_flag(superuser: User) -> None:
    assert list_page(superuser, "demo-request")["searchable"] is True
    assert list_page(superuser, "annual-leave-rule")["searchable"] is False


def test_list_hidden_for_user_without_view() -> None:
    plain = _user("adminpanel_list_plain")
    with pytest.raises(Http404):
        list_page(plain, "annual-leave-rule")


def test_unknown_slug_404(superuser: User) -> None:
    with pytest.raises(Http404):
        list_page(superuser, "no-such-model")


def test_query_count_fixed(superuser: User, django_assert_max_num_queries) -> None:  # type: ignore[no-untyped-def]
    if WELCOME_ON:
        for i in range(120):
            _demo(f"Person {i}")
        slug = "demo-request"
    else:
        for i in range(120):
            AnnualLeaveRule.objects.create(
                effective_from=datetime.date(2000, 1, 1) + datetime.timedelta(days=i),
                base_days=15,
                base_days_minor_or_disabled=20,
                brackets=[],
            )
        slug = "annual-leave-rule"
    with django_assert_max_num_queries(MEASURED_QUERIES + 1):
        list_page(superuser, slug, page=2)
