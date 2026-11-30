"""The owner's own-info routes: the personal section save for the owner (approval fields become pending requests,
a never field is 403), the owner's row routes (direct kinds only), and the profile-request routes (GET, approve,
reject, withdraw). HR's behaviour on the same routes is in test_employee_personal_write_api.py and
test_employee_personal_rows_api.py."""

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from accounts import roles
from accounts.models import User
from django.contrib.auth.models import Group, Permission
from django.test import Client
from employees.models import Employee, ProfileChangeRequest
from employees.services import history, macs_writes, profile_requests
from employees.tests.conftest import hire_values, link_login
from macs.models import CertificateRow, SpecEduType

pytestmark = pytest.mark.django_db

PASSWORD = "x-long-pass-123"  # noqa: S105
NEW_REGISTER = "УБ99112299"


@pytest.fixture
def hr_user(db: None) -> User:
    user = User.objects.create_user("own_edit_api_hr", password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name=roles.HR)[0])
    return user


@pytest.fixture
def owner(db: None) -> User:
    return User.objects.create_user("own_edit_api_owner", password=PASSWORD)


@pytest.fixture
def viewer(db: None) -> User:
    """Sees the employee (view_employees via the Accountant group) but has neither the manage nor the personal right."""
    user = User.objects.create_user("own_edit_api_viewer", password=PASSWORD)
    user.groups.add(Group.objects.get_or_create(name=roles.ACCOUNTANT)[0])
    return user


def _hire(hr_user: User, register_no: str, order_number: str) -> Employee:
    job = {
        "position": macs_writes.save_position("Нягтлан"),
        "department": macs_writes.save_department("Санхүү"),
        "employee_type": "full_time",
        "status": "active",
        "contract_type": "open_ended",
    }
    return history.hire(
        hire_values(register_no),
        {},
        start=date(2026, 1, 5),
        job=job,
        salary=Decimal("2500000"),
        by=hr_user,
        order_number=order_number,
        order_date=date(2026, 1, 5),
    )


@pytest.fixture
def hired(hr_user: User, owner: User) -> Employee:
    """Employee A: the owner's own record."""
    employee = _hire(hr_user, "УБ99112233", "1")
    link_login(employee, owner)
    return employee


@pytest.fixture
def other(hr_user: User) -> Employee:
    """Employee B: someone else's record. The owner of A has no link to it."""
    return _hire(hr_user, "УБ99112244", "2")


def _client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _save(client: Client, pk: int, section: str, values: dict[str, str], **extra: Any) -> Any:
    body = {"values": values, **extra}
    return client.post(
        f"/api/v1/employees/{pk}/personal/sections/{section}",
        data=json.dumps(body),
        content_type="application/json",
    )


def _add_row(client: Client, pk: int, kind: str, values: dict[str, str]) -> Any:
    return client.post(
        f"/api/v1/employees/{pk}/personal/{kind}",
        data=json.dumps({"values": values}),
        content_type="application/json",
    )


def _request_url(pk: int, action: str = "") -> str:
    return f"/api/v1/employees/{pk}/profile-request{action}"


def _open_request(employee: Employee, owner: User, values: dict[str, str]) -> ProfileChangeRequest:
    return profile_requests.submit(employee, owner, values)


def _certificate_values(cert: SpecEduType) -> dict[str, str]:
    return {"cert_type": str(cert.pk), "org_edu": "Мэргэжлийн сургууль", "certify_year": "2024"}


# --- the owner's section save ---------------------------------------------------------------------------------------


def test_owner_saves_a_direct_contact_field(owner: User, hired: Employee) -> None:
    client = _client(owner)
    loaded = _section_loaded(client, hired.pk, "contact")
    response = _save(client, hired.pk, "contact", {"private_phone": "99112233"}, loaded=loaded)
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is True
    assert body["pending"] == []
    hired.refresh_from_db()
    assert hired.private_phone == "99112233"


def test_owner_approval_field_becomes_a_pending_request(owner: User, hired: Employee) -> None:
    response = _save(_client(owner), hired.pk, "identity", {"register_no": NEW_REGISTER})
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is True
    assert body["pending"] == ["register_no"]
    hired.refresh_from_db()
    assert hired.register_no != NEW_REGISTER  # not written until HR approves


def test_owner_cannot_save_a_never_field_and_the_direct_field_is_unchanged(owner: User, hired: Employee) -> None:
    hired.refresh_from_db()
    before = hired.blood_type
    client = _client(owner)
    loaded = _section_loaded(client, hired.pk, "other")
    response = _save(client, hired.pk, "other", {"blood_type": "AB", "prior_service_years": "3"}, loaded=loaded)
    assert response.status_code == 403, response.content
    assert response.json()["code"] == "forbidden"
    hired.refresh_from_db()
    assert hired.blood_type == before


def test_owner_never_field_under_the_wrong_section_is_403_and_nothing_is_written(owner: User, hired: Employee) -> None:
    hired.refresh_from_db()
    before = hired.private_phone
    client = _client(owner)
    loaded = _section_loaded(client, hired.pk, "contact")
    response = _save(
        client, hired.pk, "contact", {"private_phone": "99000011", "prior_service_years": "3"}, loaded=loaded
    )
    assert response.status_code == 403, response.content
    assert response.json()["code"] == "forbidden"
    hired.refresh_from_db()
    assert hired.private_phone == before
    assert ProfileChangeRequest.objects.filter(employee=hired).count() == 0


# --- the owner's row routes -----------------------------------------------------------------------------------------


def test_owner_adds_a_direct_certificate_row(owner: User, hired: Employee) -> None:
    cert = SpecEduType.objects.get_or_create(name="Нягтлан бодогч")[0]
    response = _add_row(_client(owner), hired.pk, "certificate", _certificate_values(cert))
    assert response.status_code == 200, response.content
    assert response.json()["ok"] is True, response.content
    assert CertificateRow.objects.filter(employee=hired).count() == 1


def test_owner_deletes_own_certificate_row(owner: User, hired: Employee) -> None:
    cert = SpecEduType.objects.get_or_create(name="Нягтлан бодогч")[0]
    client = _client(owner)
    assert _add_row(client, hired.pk, "certificate", _certificate_values(cert)).json()["ok"] is True
    row = CertificateRow.objects.get(employee=hired)
    form = client.get(f"/api/v1/employees/{hired.pk}/personal/certificate/form", {"key": row.pk})
    assert form.status_code == 200, form.content
    response = client.post(
        f"/api/v1/employees/{hired.pk}/personal/certificate/{row.pk}/delete",
        data=json.dumps({"values": form.json()["hidden"]}),
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    assert response.json()["ok"] is True, response.content
    assert not CertificateRow.objects.filter(pk=row.pk).exists()


def test_owner_cannot_add_a_never_row(owner: User, hired: Employee) -> None:
    response = _add_row(_client(owner), hired.pk, "award", {"award_name": "Шагнал"})
    assert response.status_code == 403, response.content
    assert response.json()["code"] == "forbidden"


# --- the profile-request routes -------------------------------------------------------------------------------------


def test_hr_approves_a_request_through_the_route(hr_user: User, owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(hr_user).post(_request_url(hired.pk, "/approve"), content_type="application/json")
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is True
    assert body["message"] == profile_requests.APPROVED
    hired.refresh_from_db()
    assert hired.register_no == NEW_REGISTER
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.APPROVED


def test_hr_rejects_without_a_note_answers_ok_false(hr_user: User, owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(hr_user).post(
        _request_url(hired.pk, "/reject"), data=json.dumps({"note": ""}), content_type="application/json"
    )
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is False
    assert body["message"] == profile_requests.NOTE_REQUIRED
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.PENDING


def test_hr_rejects_with_a_note(hr_user: User, owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(hr_user).post(
        _request_url(hired.pk, "/reject"), data=json.dumps({"note": "Баримт дутуу"}), content_type="application/json"
    )
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is True
    assert body["message"] == profile_requests.REJECTED
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.REJECTED
    assert request.note == "Баримт дутуу"


def test_owner_cannot_approve_or_reject_their_own_request(owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    client = _client(owner)
    approve = client.post(_request_url(hired.pk, "/approve"), content_type="application/json")
    assert approve.status_code == 403, approve.content
    assert approve.json()["code"] == "forbidden"
    reject = client.post(
        _request_url(hired.pk, "/reject"), data=json.dumps({"note": "x"}), content_type="application/json"
    )
    assert reject.status_code == 403, reject.content
    assert reject.json()["code"] == "forbidden"
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.PENDING
    hired.refresh_from_db()
    assert hired.register_no != NEW_REGISTER


def test_owner_withdraws_the_request(owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(owner).post(_request_url(hired.pk, "/withdraw"), content_type="application/json")
    assert response.status_code == 200, response.content
    assert response.json()["ok"] is True
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.WITHDRAWN


def test_withdraw_by_someone_who_is_not_the_requester_is_refused(hr_user: User, owner: User, hired: Employee) -> None:
    # HR submitted this request; the owner of the record is not its requester and cannot take it back.
    request = _open_request(hired, hr_user, {"register_no": NEW_REGISTER})
    response = _client(owner).post(_request_url(hired.pk, "/withdraw"), content_type="application/json")
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is False
    assert body["message"] == profile_requests.NOT_REQUESTER
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.PENDING


def test_get_shows_old_and_new_values_to_hr(hr_user: User, owner: User, hired: Employee) -> None:
    _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(hr_user).get(_request_url(hired.pk))
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["open"] is True
    assert body["requester"]
    assert body["created"]
    item = next(entry for entry in body["items"] if entry["name"] == "register_no")
    assert item["label"] == "Регистрийн дугаар"
    assert item["old"] == hired.register_no
    assert item["new"] == NEW_REGISTER


def test_get_is_readable_by_the_owner(owner: User, hired: Employee) -> None:
    _open_request(hired, owner, {"register_no": NEW_REGISTER})
    response = _client(owner).get(_request_url(hired.pk))
    assert response.status_code == 200, response.content
    assert response.json()["open"] is True


def test_get_without_an_open_request(hr_user: User, hired: Employee) -> None:
    response = _client(hr_user).get(_request_url(hired.pk))
    assert response.status_code == 200, response.content
    assert response.json()["open"] is False
    assert response.json()["items"] == []


@pytest.mark.parametrize("action", ["", "/approve", "/reject", "/withdraw"])
def test_a_user_without_a_right_gets_403_on_every_request_route(
    viewer: User, owner: User, hired: Employee, action: str
) -> None:
    _open_request(hired, owner, {"register_no": NEW_REGISTER})
    client = _client(viewer)
    if action == "":
        response = client.get(_request_url(hired.pk))
    else:
        response = client.post(
            _request_url(hired.pk, action), data=json.dumps({"note": "x"}), content_type="application/json"
        )
    assert response.status_code == 403, response.content
    assert response.json()["code"] == "forbidden"


# --- cross-employee: the owner of A and the record of B -------------------------------------------------------------


def test_owner_of_a_cannot_reach_employee_b(owner: User, hired: Employee, other: Employee) -> None:
    other.refresh_from_db()
    before_phone = other.private_phone
    before_register = other.register_no
    client = _client(owner)
    responses = [
        client.get(_request_url(other.pk)),
        client.post(_request_url(other.pk, "/withdraw"), content_type="application/json"),
        client.post(_request_url(other.pk, "/approve"), content_type="application/json"),
        _save(client, other.pk, "contact", {"private_phone": "99000011"}),
        _save(client, other.pk, "identity", {"register_no": NEW_REGISTER}),
        _add_row(client, other.pk, "certificate", {"org_edu": "Чужой"}),
    ]
    for response in responses:
        assert response.status_code == 404, response.content
    other.refresh_from_db()
    assert other.private_phone == before_phone
    assert other.register_no == before_register
    assert ProfileChangeRequest.objects.filter(employee=other).count() == 0
    assert CertificateRow.objects.filter(employee=other).count() == 0


# --- the viewer, who can see B but holds no right ----------------------------------------------------------------


def test_viewer_cannot_save_or_add_on_employee_b(viewer: User, other: Employee) -> None:
    other.refresh_from_db()
    before_phone = other.private_phone
    client = _client(viewer)
    save = _save(client, other.pk, "contact", {"private_phone": "99000011"})
    assert save.status_code == 403, save.content
    add = _add_row(client, other.pk, "certificate", {"org_edu": "Чужой"})
    assert add.status_code == 403, add.content
    other.refresh_from_db()
    assert other.private_phone == before_phone


# --- the detail (read) flags for the owner: the personal tab knows what the owner may edit ----------------------------


def _personal(client: Client, pk: int) -> dict[str, Any]:
    response = client.get(f"/api/v1/employees/{pk}/personal")
    assert response.status_code == 200, response.content
    return response.json()


def _section(body: dict[str, Any], name: str) -> dict[str, Any]:
    return next(s for s in body["sections"] if s["name"] == name)


def _list_out(body: dict[str, Any], kind: str) -> dict[str, Any]:
    return next(item for item in body["lists"] if item["kind"] == kind)


def _field(body: dict[str, Any], section: str, name: str) -> dict[str, Any]:
    return next(f for f in _section(body, section)["fields"] if f["name"] == name)


def test_owner_sees_the_personal_sections_editable_and_the_award_list_read_only(owner: User, hired: Employee) -> None:
    body = _personal(_client(owner), hired.pk)
    for name in ("contact", "identity", "education", "other"):
        assert _section(body, name)["editable"] is True, name
    assert _list_out(body, "certificate")["editable"] is True
    assert _list_out(body, "family")["editable"] is True
    assert _list_out(body, "award")["editable"] is False


def test_owner_fields_carry_their_tier(owner: User, hired: Employee) -> None:
    body = _personal(_client(owner), hired.pk)
    assert _field(body, "identity", "register_no")["tier"] == "approval"
    assert _field(body, "contact", "private_phone")["tier"] == "direct"
    assert _field(body, "other", "prior_service_years")["tier"] == "never"
    assert _field(body, "other", "prior_service_months")["tier"] == "never"


def test_owner_section_snapshot_is_not_empty(owner: User, hired: Employee) -> None:
    body = _personal(_client(owner), hired.pk)
    loaded = json.loads(_section(body, "contact")["loaded"])
    assert {"private_phone", "phone2"} <= set(loaded)


def test_top_level_editable_is_true_for_hr_and_owner_and_false_for_a_stranger(
    hr_user: User, owner: User, hired: Employee
) -> None:
    stranger = User.objects.create_user("own_edit_api_stranger", password=PASSWORD)
    stranger.user_permissions.add(
        Permission.objects.get(content_type__app_label="macs", codename="view_personal"),
        Permission.objects.get(content_type__app_label="macs", codename="view_employees"),
    )
    assert _personal(_client(hr_user), hired.pk)["editable"] is True
    assert _personal(_client(owner), hired.pk)["editable"] is True
    assert _personal(_client(stranger), hired.pk)["editable"] is False


def test_stranger_with_only_view_personal_sees_nothing_editable_and_no_pending(owner: User, hired: Employee) -> None:
    stranger = User.objects.create_user("own_edit_api_reader", password=PASSWORD)
    stranger.user_permissions.add(
        Permission.objects.get(content_type__app_label="macs", codename="view_personal"),
        Permission.objects.get(content_type__app_label="macs", codename="view_employees"),
    )
    _open_request(hired, owner, {"register_no": NEW_REGISTER})
    body = _personal(_client(stranger), hired.pk)
    assert all(section["editable"] is False for section in body["sections"])
    assert all(section["fields"] == [] and section["loaded"] == "" for section in body["sections"])
    assert all(item["editable"] is False for item in body["lists"])
    assert body["pending"] == {"id": None, "names": []}


def test_owner_pending_is_none_without_an_open_request(owner: User, hired: Employee) -> None:
    body = _personal(_client(owner), hired.pk)
    assert body["pending"] == {"id": None, "names": []}


def test_owner_pending_names_the_open_request_fields(owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    body = _personal(_client(owner), hired.pk)
    assert body["pending"] == {"id": request.pk, "names": ["register_no"]}


def test_hr_sees_the_pending_names_and_direct_tier_everywhere(hr_user: User, owner: User, hired: Employee) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    body = _personal(_client(hr_user), hired.pk)
    assert body["pending"] == {"id": request.pk, "names": ["register_no"]}
    assert _field(body, "identity", "register_no")["tier"] == "direct"
    assert _field(body, "contact", "private_phone")["tier"] == "direct"
    assert _list_out(body, "award")["editable"] is True


# --- HR needs the personal right too for a profile request --------------------------------------------------------


@pytest.fixture
def manager_no_personal(db: None) -> User:
    """Manages employees and sees them, but has no personal right: the request holds personal data, so it is refused."""
    user = User.objects.create_user("own_edit_api_mgr", password=PASSWORD)
    perms = Permission.objects.filter(
        content_type__app_label="macs", codename__in=("view_employees", "manage_employees")
    )
    assert perms.count() == 2  # the test is only meaningful if both rights exist under the macs app
    user.user_permissions.add(*perms)
    return user


def test_manager_without_view_personal_is_403_on_get_approve_and_reject(
    manager_no_personal: User, owner: User, hired: Employee
) -> None:
    request = _open_request(hired, owner, {"register_no": NEW_REGISTER})
    client = _client(manager_no_personal)
    get = client.get(_request_url(hired.pk))
    assert get.status_code == 403, get.content
    assert get.json()["code"] == "forbidden"
    approve = client.post(_request_url(hired.pk, "/approve"), content_type="application/json")
    assert approve.status_code == 403, approve.content
    reject = client.post(
        _request_url(hired.pk, "/reject"), data=json.dumps({"note": "x"}), content_type="application/json"
    )
    assert reject.status_code == 403, reject.content
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.PENDING
    hired.refresh_from_db()
    assert hired.register_no != NEW_REGISTER


# --- the owner's section save needs the snapshot for a direct field -------------------------------------------------


def _section_loaded(client: Client, pk: int, section: str) -> str:
    """The `loaded` snapshot the personal tab hands the page for one section (what React posts back)."""
    body = client.get(f"/api/v1/employees/{pk}/personal").json()
    return next(entry for entry in body["sections"] if entry["name"] == section)["loaded"]


def test_owner_direct_post_without_loaded_is_400_and_nothing_is_written(owner: User, hired: Employee) -> None:
    hired.refresh_from_db()
    before = hired.private_phone
    response = _save(_client(owner), hired.pk, "contact", {"private_phone": "99000011"})
    assert response.status_code == 400, response.content
    assert response.json()["field_errors"]["loaded"]
    hired.refresh_from_db()
    assert hired.private_phone == before


def test_owner_direct_post_with_empty_loaded_is_400(owner: User, hired: Employee) -> None:
    response = _save(_client(owner), hired.pk, "contact", {"private_phone": "99000011"}, loaded="")
    assert response.status_code == 400, response.content
    assert response.json()["form_errors"]


def test_owner_direct_post_with_outdated_loaded_is_a_clash_and_nothing_is_overwritten(
    owner: User, hired: Employee
) -> None:
    client = _client(owner)
    loaded = _section_loaded(client, hired.pk, "contact")
    Employee.objects.filter(pk=hired.pk).update(private_phone="99555555")  # HR changed it after the page was shown
    response = _save(client, hired.pk, "contact", {"private_phone": "99000011"}, loaded=loaded)
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is False
    assert "private_phone" in body["conflicts"]
    hired.refresh_from_db()
    assert hired.private_phone == "99555555"


def test_owner_approval_only_post_without_loaded_still_creates_a_request(owner: User, hired: Employee) -> None:
    response = _save(_client(owner), hired.pk, "identity", {"register_no": NEW_REGISTER})
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ok"] is True
    assert body["pending"] == ["register_no"]
    assert ProfileChangeRequest.objects.filter(employee=hired, status="pending").count() == 1
