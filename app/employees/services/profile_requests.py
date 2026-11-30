"""Profile change requests (spec own-info-edit): an employee's sensitive personal changes wait here until HR decides.

submit() keeps one open request per employee. approve() applies the values through the HR write path
(page_writes.save_section), so the same validation, stale check and activity log apply. reject() and withdraw() close
the request. Every function runs in one transaction; a refused action raises ProfileRequestError with the text to show.
"""

from accounts.models import User
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import QueryDict
from django.utils import timezone

from employees import access, sections, stale
from employees.forms import EmployeeForm
from employees.models import ActivityEntry, ActivityKind, Employee, ProfileChangeRequest

# Private helper of employees.sections; used so the posted value matches the stale snapshot exactly (the same
# conversion page_writes uses). Not made public here, to leave sections.py unchanged.
from employees.sections import _posted_from_loaded
from employees.services import page_writes

KNOWN_FIELDS: frozenset[str] = frozenset(name for names in sections.SECTIONS.values() for name in names)
NOT_FOUND = "Хүсэлт олдсонгүй."
NOTHING_TO_APPROVE = "Хүсэлтэд батлах талбар алга."
NO_CHANGE = "Өөрчлөлт алга."
ALREADY_DECIDED = "Хүсэлт аль хэдийн шийдэгдсэн."
NOT_REQUESTER = "Зөвхөн хүсэлт гаргагч цуцлах боломжтой."
NOTE_REQUIRED = "Татгалзсан шалтгаанаа бичнэ үү."
NOTE_TOO_LONG = "Тэмдэглэл 200 тэмдэгтээс хэтрэхгүй байна."
SUBMITTED = "Өөрчлөлтийн хүсэлт илгээв"
APPROVED = "Хүсэлт батлав"
REJECTED = "Хүсэлт татгалзав"
NOTE_MAX = 200


class ProfileRequestError(Exception):
    """A refused request action; the message is the user-facing text."""


def open_for(employee: Employee) -> ProfileChangeRequest | None:
    """The employee's pending request, or None."""
    return ProfileChangeRequest.objects.filter(employee=employee, status=ProfileChangeRequest.Status.PENDING).first()


def _log(employee: Employee, by: User, message: str) -> None:
    ActivityEntry.objects.create(employee=employee, by=by, kind=ActivityKind.CHANGED, personal=True, message=message)


def _lock_pending(request: ProfileChangeRequest) -> None:
    """Lock the request row and refuse it when it was deleted or already decided. Reloads the passed object."""
    status = (
        ProfileChangeRequest.objects.select_for_update().values_list("status", flat=True).filter(pk=request.pk).first()
    )
    if status is None:
        raise ProfileRequestError(NOT_FOUND)
    if status != ProfileChangeRequest.Status.PENDING:
        raise ProfileRequestError(ALREADY_DECIDED)
    request.refresh_from_db()


def _refuse_unknown(values: dict[str, str]) -> None:
    """A field outside every section is never written: refuse the whole request rather than drop the field."""
    for name in values:
        if name not in KNOWN_FIELDS:
            raise ProfileRequestError(f"Тодорхойгүй талбар: {name}")


def _decide(request: ProfileChangeRequest, by: User, status: str) -> None:
    request.status = status
    request.decided_by = by
    request.decided_at = timezone.now()
    request.save()


def _first_error(result: page_writes.SaveResult) -> str:
    for messages in result.field_errors.values():
        if messages:
            return messages[0]
    if result.form_errors:
        return result.form_errors[0]
    return "Хүсэлтийг батлаж чадсангүй."


def _merge_open(employee: Employee, values: dict[str, str]) -> ProfileChangeRequest | None:
    """Merge the values into the employee's pending request (locked), or return None when there is none."""
    request = (
        ProfileChangeRequest.objects.select_for_update()
        .filter(employee=employee, status=ProfileChangeRequest.Status.PENDING)
        .first()
    )
    if request is not None:
        request.values = {**request.values, **values}
        request.save()
    return request


def submit(employee: Employee, by: User, values: dict[str, str]) -> ProfileChangeRequest:
    """Send the changed values for HR's approval. A pending request is kept and gets the values merged over its own."""
    if not values:
        raise ProfileRequestError(NO_CHANGE)
    _refuse_unknown(values)
    with transaction.atomic():
        request = _merge_open(employee, values)
        if request is None:
            try:
                # A savepoint, so a lost race (another submit created the open row first) leaves this one usable.
                with transaction.atomic():
                    request = ProfileChangeRequest.objects.create(employee=employee, requester=by, values=dict(values))
            except IntegrityError:
                request = _merge_open(employee, values)
                if request is None:
                    raise
        _log(employee, by, SUBMITTED)
    return request


def withdraw(request: ProfileChangeRequest, by: User) -> None:
    """The requester takes a pending request back."""
    with transaction.atomic():
        _lock_pending(request)
        if request.requester_id != by.pk:
            raise ProfileRequestError(NOT_REQUESTER)
        request.status = ProfileChangeRequest.Status.WITHDRAWN
        request.save()


def _refuse_unless_decider(request: ProfileChangeRequest, by: User) -> None:
    """Deciding a request needs the manage right and the personal right on this employee (the request holds personal
    data). Checked before anything is written, so a refusal never happens mid-transaction."""
    if not (access.can_manage(by) and access.can_view_personal(by, request.employee)):
        raise PermissionDenied


def approve(request: ProfileChangeRequest, by: User) -> page_writes.SaveResult:
    """HR applies the requested values through the HR write path. The stored value is not checked (HR's decision
    wins), so each section's `loaded` snapshot is taken fresh. Any refused section rolls the whole approval back.
    A request with nothing to write is refused and stays pending, never closed as approved."""
    _refuse_unless_decider(request, by)
    result: page_writes.SaveResult | None = None
    with transaction.atomic():
        _lock_pending(request)
        _refuse_unknown(request.values)
        employee = request.employee
        for section, names in sections.SECTIONS.items():
            fields = [name for name in names if name in request.values]
            if not fields:
                continue
            stored = Employee.objects.get(pk=employee.pk)
            post = QueryDict(mutable=True)
            for name in fields:
                post[name] = _posted_from_loaded(request.values[name])
            post[stale.LOADED] = stale.snapshot(EmployeeForm(employee=stored, user=by))
            result = page_writes.save_section(by, stored, section, post)
            if not result.ok:
                raise ProfileRequestError(_first_error(result))
        if result is None:
            raise ProfileRequestError(NOTHING_TO_APPROVE)
        _decide(request, by, ProfileChangeRequest.Status.APPROVED)
        _log(employee, by, APPROVED)
    return result


def reject(request: ProfileChangeRequest, by: User, note: str) -> None:
    """HR closes a pending request without applying it; the note (required) says why."""
    _refuse_unless_decider(request, by)
    text = note.strip()
    with transaction.atomic():
        _lock_pending(request)
        if not text:
            raise ProfileRequestError(NOTE_REQUIRED)
        if len(text) > NOTE_MAX:
            raise ProfileRequestError(NOTE_TOO_LONG)
        request.note = text
        _decide(request, by, ProfileChangeRequest.Status.REJECTED)
        _log(request.employee, by, REJECTED)
