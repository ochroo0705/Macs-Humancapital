"""The employee's own save of one section (page_writes.save_own_section, spec own-info-edit): direct fields are
written at once, approval fields go to HR as a profile change request, never-tier fields are refused before anything
is written."""

import pytest
from accounts.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404, QueryDict
from django.test import RequestFactory
from macs.models import City, District

from employees import stale
from employees.models import ActivityEntry, Employee, ProfileChangeRequest
from employees.services import page_writes, profile_requests, records

from .conftest import link_login

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(hired: Employee) -> User:
    user = User.objects.create_user("own_section_owner", password="x-long-pass-123")  # noqa: S106
    link_login(hired, user)
    return user


def _post(data: dict[str, str]) -> QueryDict:
    return RequestFactory().post("/employees/1/save/", data).POST


def _requests(employee: Employee) -> list[ProfileChangeRequest]:
    return list(ProfileChangeRequest.objects.filter(employee=employee, status="pending"))


def test_owner_direct_field_is_written_and_nothing_pending(hired: Employee, owner: User) -> None:
    result = page_writes.save_own_section(owner, hired, "contact", _post({"private_phone": "99001122"}))
    assert result.ok is True
    assert result.pending == []
    hired.refresh_from_db()
    assert hired.private_phone == "99001122"
    assert _requests(hired) == []


def test_owner_approval_field_creates_a_request_and_is_not_written(hired: Employee, owner: User) -> None:
    before = hired.register_no
    result = page_writes.save_own_section(owner, hired, "identity", _post({"register_no": "УБ77665544"}))
    assert result.ok is True
    assert result.pending == ["register_no"]
    hired.refresh_from_db()
    assert hired.register_no == before
    (request,) = _requests(hired)
    assert request.values == {"register_no": "УБ77665544"}
    assert request.requester == owner


def test_mixed_post_writes_direct_and_requests_approval(hired: Employee, owner: User) -> None:
    city = City.objects.create(name="Улаанбаатар")  # a birth place needs its city and district (EmployeeForm.clean)
    district = District.objects.create(name="Баянгол", city=city)
    result = page_writes.save_own_section(
        owner,
        hired,
        "identity",
        _post(
            {
                "register_no": "УБ77665544",
                "birth_city": str(city.pk),
                "birth_district": str(district.pk),
                "birth_place_text": "Хөвсгөл",
            }
        ),
    )
    assert result.ok is True
    assert result.pending == ["register_no"]
    hired.refresh_from_db()
    assert hired.register_no == "УБ99112233"
    assert records.birth_place_text(hired).endswith("Хөвсгөл")  # the city and district come first in the display
    (request,) = _requests(hired)
    assert request.values == {"register_no": "УБ77665544"}


def test_never_field_is_refused_and_nothing_is_written(hired: Employee, owner: User) -> None:
    before = hired.blood_type  # a direct field of the "other" section, changed in the same post
    with pytest.raises(PermissionDenied):
        page_writes.save_own_section(owner, hired, "other", _post({"blood_type": "AB", "prior_service_years": "3"}))
    hired.refresh_from_db()
    assert hired.blood_type == before
    assert _requests(hired) == []


def test_never_field_under_the_wrong_section_is_refused_and_nothing_is_written(hired: Employee, owner: User) -> None:
    before_phone = hired.private_phone
    before_events = ActivityEntry.objects.filter(employee=hired).count()
    with pytest.raises(PermissionDenied):
        # prior_service_years belongs to "other", not to "contact"; the direct phone in the same post is not written
        page_writes.save_own_section(
            owner, hired, "contact", _post({"private_phone": "99001122", "prior_service_years": "3"})
        )
    hired.refresh_from_db()
    assert hired.private_phone == before_phone
    assert ActivityEntry.objects.filter(employee=hired).count() == before_events
    assert _requests(hired) == []


def test_unknown_field_name_is_refused_and_nothing_is_written(hired: Employee, owner: User) -> None:
    before_phone = hired.private_phone
    with pytest.raises(PermissionDenied):
        page_writes.save_own_section(owner, hired, "contact", _post({"private_phone": "99001122", "no_such": "x"}))
    hired.refresh_from_db()
    assert hired.private_phone == before_phone


def test_unknown_section_for_a_non_owner_is_permission_denied(hired: Employee, owner: User) -> None:
    stranger = User.objects.create_user("own_section_stranger_404", password="x-long-pass-123")  # noqa: S106
    with pytest.raises(PermissionDenied):
        page_writes.save_own_section(stranger, hired, "nope", _post({"private_phone": "99001122"}))


def test_result_loaded_is_the_fresh_snapshot_for_the_owner(hired: Employee, owner: User) -> None:
    result = page_writes.save_own_section(owner, hired, "contact", _post({"private_phone": "99001122"}))
    fresh = Employee.objects.get(pk=hired.pk)
    assert result.loaded
    assert result.loaded == stale.snapshot(page_writes.employee_form(owner, fresh))


def test_direct_write_is_logged_with_the_owner_as_actor(hired: Employee, owner: User) -> None:
    page_writes.save_own_section(owner, hired, "contact", _post({"private_phone": "99001122"}))
    assert ActivityEntry.objects.filter(employee=hired, by=owner).exists()


def test_direct_write_is_rolled_back_when_the_request_submit_fails(
    hired: Employee, owner: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*args: object, **kwargs: object) -> None:
        raise profile_requests.ProfileRequestError("Хүсэлт илгээж чадсангүй.")

    monkeypatch.setattr(profile_requests, "submit", refused)
    city = City.objects.create(name="Дархан")
    district = District.objects.create(name="Дархан сум", city=city)
    before = records.birth_place_text(hired)
    result = page_writes.save_own_section(
        owner,
        hired,
        "identity",
        _post(
            {
                "register_no": "УБ77665544",
                "birth_city": str(city.pk),
                "birth_district": str(district.pk),
                "birth_place_text": "Хөвсгөл",
            }
        ),
    )
    assert result.ok is False
    assert result.pending == []
    hired.refresh_from_db()
    assert records.birth_place_text(hired) == before  # the direct birth place in the same call was rolled back
    assert _requests(hired) == []


def test_another_employee_is_refused(hired: Employee, owner: User) -> None:
    stranger = User.objects.create_user("own_section_stranger", password="x-long-pass-123")  # noqa: S106
    with pytest.raises(PermissionDenied):
        page_writes.save_own_section(stranger, hired, "contact", _post({"private_phone": "99001122"}))
    hired.refresh_from_db()
    assert hired.private_phone != "99001122"


def test_unknown_section_is_404(hired: Employee, owner: User) -> None:
    with pytest.raises(Http404):
        page_writes.save_own_section(owner, hired, "nope", _post({"private_phone": "99001122"}))


def test_invalid_direct_value_writes_nothing_and_creates_no_request(hired: Employee, owner: User) -> None:
    register_before = hired.register_no
    place_before = records.birth_place_text(hired)
    result = page_writes.save_own_section(
        owner, hired, "identity", _post({"birth_place_text": "x" * 500, "register_no": "УБ77665544"})
    )
    assert result.ok is False
    assert result.pending == []
    hired.refresh_from_db()
    assert hired.register_no == register_before
    assert records.birth_place_text(hired) == place_before
    assert _requests(hired) == []


def test_approval_value_equal_to_stored_creates_no_request(hired: Employee, owner: User) -> None:
    result = page_writes.save_own_section(owner, hired, "identity", _post({"register_no": "УБ99112233"}))
    assert result.ok is True
    assert result.pending == []
    assert _requests(hired) == []
