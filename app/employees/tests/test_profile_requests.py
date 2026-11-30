"""The profile change request model (spec own-info-edit): one open request per employee."""

import pytest
from accounts.models import User
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction

from employees.models import ActivityEntry, Employee, ProfileChangeRequest
from employees.services import profile_requests
from employees.services.profile_requests import ProfileRequestError

pytestmark = pytest.mark.django_db


@pytest.fixture
def requester() -> User:
    return User.objects.create_user("profile_req_user", password="x-long-pass-123")  # noqa: S106


def _request(employee: Employee, user: User, status: str = "pending") -> ProfileChangeRequest:
    return ProfileChangeRequest.objects.create(
        employee=employee, requester=user, values={"private_phone": "99112233"}, status=status
    )


def test_one_open_request_per_employee(hired: Employee, requester: User) -> None:
    _request(hired, requester)
    with pytest.raises(IntegrityError), transaction.atomic():
        _request(hired, requester)


def test_rejected_and_pending_request_together_allowed(hired: Employee, requester: User) -> None:
    _request(hired, requester, status="rejected")
    _request(hired, requester)
    assert ProfileChangeRequest.objects.filter(employee=hired).count() == 2


def _user(role: str, name: str) -> User:
    user = User.objects.create_user(name, password="x-long-pass-123")  # noqa: S106
    user.groups.add(Group.objects.get(name=role))
    return user


@pytest.fixture
def hr() -> User:
    return _user("HR", "profile_hr_manager")


def test_submit_twice_keeps_one_pending_row_with_merged_values(hired: Employee, requester: User) -> None:
    profile_requests.submit(hired, requester, {"private_phone": "99112233"})
    profile_requests.submit(hired, requester, {"private_phone": "88776655", "phone2": "77001122"})
    rows = ProfileChangeRequest.objects.filter(employee=hired, status="pending")
    assert rows.count() == 1
    assert rows.get().values == {"private_phone": "88776655", "phone2": "77001122"}
    assert profile_requests.open_for(hired) == rows.get()


def test_submit_logs_a_personal_activity_entry(hired: Employee, requester: User) -> None:
    profile_requests.submit(hired, requester, {"private_phone": "99112233"})
    assert ActivityEntry.objects.filter(
        employee=hired, personal=True, by=requester, message="Өөрчлөлтийн хүсэлт илгээв"
    ).exists()


def test_approve_writes_register_no(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"register_no": "УБ77665544"})
    result = profile_requests.approve(req, hr)
    assert result is not None and result.ok
    hired.refresh_from_db()
    assert hired.register_no == "УБ77665544"
    req.refresh_from_db()
    assert req.status == "approved"
    assert req.decided_by == hr and req.decided_at is not None
    assert ActivityEntry.objects.filter(employee=hired, personal=True, message="Хүсэлт батлав").exists()


def test_approve_invalid_value_raises_and_changes_nothing(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"register_no": "bad"})
    with pytest.raises(ProfileRequestError):
        profile_requests.approve(req, hr)
    hired.refresh_from_db()
    assert hired.register_no == "УБ99112233"
    req.refresh_from_db()
    assert req.status == "pending"


def test_approve_applies_after_stored_value_changed_meanwhile(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    Employee.objects.filter(pk=hired.pk).update(private_phone="55555555")  # MACS changed it meanwhile
    result = profile_requests.approve(req, hr)
    assert result is not None and result.ok
    hired.refresh_from_db()
    assert hired.private_phone == "99887766"


@pytest.mark.parametrize("role", ["Employee", "Accountant"])
def test_approve_and_reject_without_manage_right_are_refused(hired: Employee, requester: User, role: str) -> None:
    user = _user(role, f"profile_no_manage_{role.lower()}")
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    with pytest.raises(PermissionDenied):
        profile_requests.approve(req, user)
    with pytest.raises(PermissionDenied):
        profile_requests.reject(req, user, "Шалтгаан")
    req.refresh_from_db()
    assert req.status == "pending"


def test_reject_without_note_raises(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    with pytest.raises(ProfileRequestError):
        profile_requests.reject(req, hr, "   ")
    req.refresh_from_db()
    assert req.status == "pending"


def test_reject_sets_rejected_with_note_and_logs(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    profile_requests.reject(req, hr, "Баримт дутуу")
    req.refresh_from_db()
    assert req.status == "rejected"
    assert req.note == "Баримт дутуу"
    assert req.decided_by == hr
    assert ActivityEntry.objects.filter(employee=hired, personal=True, message="Хүсэлт татгалзав").exists()


def test_approving_twice_raises_already_decided(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    profile_requests.approve(req, hr)
    with pytest.raises(ProfileRequestError) as first:
        profile_requests.approve(req, hr)
    assert str(first.value) == "Хүсэлт аль хэдийн шийдэгдсэн."
    with pytest.raises(ProfileRequestError) as second:
        profile_requests.reject(req, hr, "Шалтгаан")
    assert str(second.value) == "Хүсэлт аль хэдийн шийдэгдсэн."


def test_withdraw_by_another_user_is_refused(hired: Employee, requester: User) -> None:
    other = User.objects.create_user("profile_other_user", password="x-long-pass-123")  # noqa: S106
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    with pytest.raises(ProfileRequestError):
        profile_requests.withdraw(req, other)
    req.refresh_from_db()
    assert req.status == "pending"


def test_withdraw_by_requester_sets_withdrawn(hired: Employee, requester: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    profile_requests.withdraw(req, requester)
    req.refresh_from_db()
    assert req.status == "withdrawn"
    assert profile_requests.open_for(hired) is None


def test_submit_unknown_field_is_refused_and_writes_nothing(hired: Employee, requester: User) -> None:
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.submit(hired, requester, {"private_phone": "99112233", "salary": "1"})
    assert str(exc.value) == "Тодорхойгүй талбар: salary"
    assert not ProfileChangeRequest.objects.filter(employee=hired).exists()


def test_approve_refuses_stored_unknown_field_and_stays_pending(hired: Employee, requester: User, hr: User) -> None:
    req = ProfileChangeRequest.objects.create(employee=hired, requester=requester, values={"salary": "1"})
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.approve(req, hr)
    assert str(exc.value) == "Тодорхойгүй талбар: salary"
    req.refresh_from_db()
    assert req.status == "pending"


def test_approve_with_nothing_to_write_raises_and_stays_pending(hired: Employee, requester: User, hr: User) -> None:
    # submit() refuses an empty change, so an empty row can only come from outside it; approve() must still refuse it.
    req = ProfileChangeRequest.objects.create(employee=hired, requester=requester, values={})
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.approve(req, hr)
    assert str(exc.value) == "Хүсэлтэд батлах талбар алга."
    req.refresh_from_db()
    assert req.status == "pending"
    assert not ActivityEntry.objects.filter(employee=hired, message="Хүсэлт батлав").exists()


def test_submit_after_race_merges_into_the_row_the_other_submit_created(
    hired: Employee, requester: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The open row exists, but this submit does not see it on its first look (as if it was created concurrently).
    profile_requests.submit(hired, requester, {"private_phone": "99112233"})
    real_merge = profile_requests._merge_open
    calls: list[int] = []

    def first_look_misses(employee: Employee, values: dict[str, str]) -> ProfileChangeRequest | None:
        calls.append(1)
        return None if len(calls) == 1 else real_merge(employee, values)

    monkeypatch.setattr(profile_requests, "_merge_open", first_look_misses)
    request = profile_requests.submit(hired, requester, {"phone2": "77001122"})
    assert len(calls) == 2
    rows = ProfileChangeRequest.objects.filter(employee=hired, status="pending")
    assert rows.count() == 1
    assert rows.get().pk == request.pk
    assert rows.get().values == {"private_phone": "99112233", "phone2": "77001122"}


def test_reject_note_over_200_characters_is_refused(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.reject(req, hr, "а" * 201)
    assert str(exc.value) == "Тэмдэглэл 200 тэмдэгтээс хэтрэхгүй байна."
    req.refresh_from_db()
    assert req.status == "pending"


def test_withdraw_on_an_already_decided_request_is_refused(hired: Employee, requester: User, hr: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    profile_requests.reject(req, hr, "Баримт дутуу")
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.withdraw(req, requester)
    assert str(exc.value) == "Хүсэлт аль хэдийн шийдэгдсэн."


def test_submit_after_an_approval_opens_a_new_pending_row(hired: Employee, requester: User, hr: User) -> None:
    first = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    profile_requests.approve(first, hr)
    second = profile_requests.submit(hired, requester, {"phone2": "77001122"})
    assert second.pk != first.pk
    assert second.status == "pending"
    assert profile_requests.open_for(hired) == second
    assert second.values == {"phone2": "77001122"}


def test_action_on_a_deleted_request_raises_not_found(hired: Employee, requester: User) -> None:
    req = profile_requests.submit(hired, requester, {"private_phone": "99887766"})
    pk = req.pk
    ProfileChangeRequest.objects.filter(pk=pk).delete()  # req is now a stale instance that still carries its pk
    assert req.pk == pk
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.withdraw(req, requester)
    assert str(exc.value) == "Хүсэлт олдсонгүй."


def test_empty_submit_is_refused_and_creates_no_row(hired: Employee, requester: User) -> None:
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.submit(hired, requester, {})
    assert str(exc.value) == "Өөрчлөлт алга."
    assert not ProfileChangeRequest.objects.filter(employee=hired).exists()


def test_multi_section_approve_rolls_back_when_a_later_section_fails(
    hired: Employee, requester: User, hr: User
) -> None:
    # identity (saves first, in SECTIONS order) takes clan_name; contact fails on a phone over its 14-character limit.
    req = profile_requests.submit(hired, requester, {"clan_name": "Ботгон", "private_phone": "1" * 15})
    with pytest.raises(ProfileRequestError) as exc:
        profile_requests.approve(req, hr)
    assert str(exc.value)  # the first field error text, user-facing
    hired.refresh_from_db()
    assert hired.clan_name != "Ботгон"  # section 1 was rolled back with the rest
    req.refresh_from_db()
    assert req.status == "pending"
    assert not ActivityEntry.objects.filter(employee=hired, message="Хүсэлт батлав").exists()


def test_approve_and_reject_need_the_personal_right_too(hired: Employee, requester: User) -> None:
    """A manager who may not see personal data cannot decide a request: refused before anything is written."""
    manager = User.objects.create_user("profile_req_mgr_no_personal", password="x-long-pass-123")  # noqa: S106
    perms = Permission.objects.filter(
        content_type__app_label="macs", codename__in=("view_employees", "manage_employees")
    )
    assert perms.count() == 2
    manager.user_permissions.add(*perms)
    request = _request(hired, requester)
    with pytest.raises(PermissionDenied):
        profile_requests.approve(request, manager)
    with pytest.raises(PermissionDenied):
        profile_requests.reject(request, manager, "x")
    request.refresh_from_db()
    assert request.status == ProfileChangeRequest.Status.PENDING
