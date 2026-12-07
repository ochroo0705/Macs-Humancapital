"""The public employee form's rules with no request: the page to draw, the final submit and the draft save.

The views (employees/views_apply.py) and the API (app/api/apply.py) are thin adapters over this module. Spec:
docs/superpowers/specs/2026-11-08-employee-self-form-design.md. Headers, the unknown-token throttle and the HTTP status
codes stay with the callers.
"""

import json
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from django import forms
from django.core.files.uploadedfile import UploadedFile

from employees.forms import EducationRowForm, EmployeeForm, FamilyRowForm, HireContactForm
from employees.models import CompanySettings, SelfFormInvitation, SelfFormStatus
from employees.selfform import service
from employees.selfform.answers import (
    CONTACT_FIELDS,
    EDUCATION_FIELDS,
    FAMILY_FIELDS,
    MAX_BODY_BYTES,
    MAX_EDUCATION,
    MAX_FAMILY,
    MSG_BODY_TOO_LARGE,
    PERSON_FIELDS,
    REQUIRED_PERSON,
    AnswerErrors,
    store_photo,
)
from employees.selfform.notice import notice_digest, notice_for
from employees.selfform.postform import EDU_PREFIX, FAM_PREFIX, initial_from_answers
from employees.selfform.service import NoticeChangedError, SelfFormError

FIELDS_TO_CHECK = "Доорх талбаруудыг шалгаад дахин илгээнэ үү."
MSG_TOO_MANY_FIELDS = "Оруулсан мэдээлэл хэт их байна. Энэ удаа хадгалагдсангүй."
UNKNOWN_TOKEN_LIMIT = 20  # lookups of unknown tokens per IP ...
UNKNOWN_TOKEN_WINDOW = 600  # ... within this many seconds
ROW_PLACEHOLDER = "__i__"  # the index of a row in the <template data-row-template>; the script replaces it

_PREFIX_BY_KEY = {"education": EDU_PREFIX, "family": FAM_PREFIX}

SubmitCode = Literal["done", "closed", "refused", "too_large", "bad_size"]


@dataclass
class ApplyField:
    """One input as the template draws it. Names, labels and choices come from the real forms."""

    name: str
    label: str
    required: bool
    value: str
    input_type: str
    max_length: int | None
    choices: list[tuple[str, str]] | None
    errors: list[str] = field(default_factory=list)


@dataclass
class ApplyRow:
    """One education or family row: its index (or the placeholder for the template) and its inputs."""

    index: int | str
    fields: list[ApplyField]


@dataclass
class ApplyPage:
    """Everything the form page shows, filled with the given answers."""

    person_fields: list[ApplyField]
    education_rows: list[ApplyRow]
    family_rows: list[ApplyRow]
    contact_fields: list[ApplyField]
    education_template: ApplyRow
    family_template: ApplyRow
    notice: str
    notice_digest: str
    hr_note: str
    has_photo: bool
    errors: list[str]
    agreed_correct: bool
    consent: bool
    max_education: int
    max_family: int


@dataclass
class SubmitOutcome:
    """The answer to a final submit. `refused` keeps the draft; `errors` is by answer path, or {"form"/"body"/...}."""

    code: SubmitCode
    errors: dict[str, list[str]]
    agreed: bool
    consent: bool


def lookup(token: str) -> SelfFormInvitation | None:
    return service.get_for_token(token)


def state_of(inv: SelfFormInvitation) -> Literal["open", "closed"]:
    return "open" if service.is_fillable(inv) else "closed"


def stored_answers(inv: SelfFormInvitation) -> dict[str, Any]:
    try:
        data = json.loads(inv.answers or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _answer_list(answers: dict[str, Any], key: str) -> list[Any]:
    value = answers.get(key)
    return value if isinstance(value, list) else []


def _html_name(path: str) -> str | None:
    """The input name for an error path such as person.register_no or education.2.start_year; None if no input."""
    parts = path.split(".")
    if len(parts) == 2 and parts[0] in ("person", "contact"):
        return f"{parts[0]}-{parts[1]}"
    if len(parts) == 3 and parts[0] in _PREFIX_BY_KEY and parts[1].isdigit():
        return f"{_PREFIX_BY_KEY[parts[0]]}-{parts[1]}-{parts[2]}"
    return None


def _split_errors(errors: dict[str, list[str]]) -> tuple[dict[str, list[str]], list[str]]:
    """Errors that belong to one input (by input name), and the messages that belong to the whole form."""
    by_field: dict[str, list[str]] = {}
    whole: list[str] = []
    for path, messages in errors.items():
        name = _html_name(path)
        if name is None:
            whole.extend(messages)
        else:
            by_field.setdefault(name, []).extend(messages)
    return by_field, whole


def _field(
    form_field: forms.Field,
    name: str,
    initial: dict[str, str],
    errors: dict[str, list[str]],
    *,
    required: bool,
) -> ApplyField:
    choices: list[tuple[str, str]] | None = None
    if isinstance(form_field, forms.ModelChoiceField):
        queryset: Any = form_field.queryset
        choices = [("", "")] + [(str(obj.pk), form_field.label_from_instance(obj)) for obj in queryset]
    elif isinstance(form_field, forms.ChoiceField):
        options = cast("list[tuple[Any, Any]]", form_field.choices)
        choices = [("", "")] + [(str(value), str(label)) for value, label in options if value not in (None, "")]
    if isinstance(form_field, forms.DateField):
        input_type = "date"
    elif isinstance(form_field, forms.EmailField):
        input_type = "email"
    else:
        input_type = "text"
    max_length = getattr(form_field, "max_length", None)
    return ApplyField(
        name=name,
        label=str(form_field.label),
        required=required,
        value=initial.get(name, ""),
        input_type=input_type,
        max_length=max_length if isinstance(max_length, int) else None,
        choices=choices,
        errors=errors.get(name, []),
    )


def _rows(
    row_form: forms.Form,
    prefix: str,
    names: tuple[str, ...],
    stored: list[Any],
    initial: dict[str, str],
    errors: dict[str, list[str]],
) -> list[ApplyRow]:
    """One entry per stored row, or one blank row when there are none. Each entry lists its inputs."""
    rows: list[ApplyRow] = []
    for index in range(max(1, len(stored))):
        inputs = [
            _field(
                row_form.fields[name],
                f"{prefix}-{index}-{name}",
                initial,
                errors,
                required=row_form.fields[name].required,
            )
            for name in names
        ]
        rows.append(ApplyRow(index=index, fields=inputs))
    return rows


def _template_row(row_form: forms.Form, prefix: str, names: tuple[str, ...]) -> ApplyRow:
    """A blank row whose input names carry ROW_PLACEHOLDER instead of an index (the <template> the script clones)."""
    inputs = [
        _field(
            row_form.fields[name],
            f"{prefix}-{ROW_PLACEHOLDER}-{name}",
            {},
            {},
            required=row_form.fields[name].required,
        )
        for name in names
    ]
    return ApplyRow(index=ROW_PLACEHOLDER, fields=inputs)


def build_page(
    inv: SelfFormInvitation,
    answers: dict[str, Any],
    errors: dict[str, list[str]],
    *,
    agreed: bool,
    consent: bool,
) -> ApplyPage:
    """The form filled with the given answers (stored or posted), with the errors next to their inputs."""
    initial = initial_from_answers(answers)
    by_field, whole = _split_errors(errors)
    if by_field:
        whole.insert(0, FIELDS_TO_CHECK)
    person_form = EmployeeForm()
    contact_form = HireContactForm()
    notice = notice_for(CompanySettings.get())
    return ApplyPage(
        person_fields=[
            _field(person_form.fields[name], f"person-{name}", initial, by_field, required=name in REQUIRED_PERSON)
            for name in PERSON_FIELDS
        ],
        education_rows=_rows(
            EducationRowForm(),
            EDU_PREFIX,
            EDUCATION_FIELDS,
            _answer_list(answers, "education"),
            initial,
            by_field,
        ),
        family_rows=_rows(
            FamilyRowForm(),
            FAM_PREFIX,
            FAMILY_FIELDS,
            _answer_list(answers, "family"),
            initial,
            by_field,
        ),
        contact_fields=[
            _field(contact_form.fields[name], f"contact-{name}", initial, by_field, required=False)
            for name in CONTACT_FIELDS
        ],
        education_template=_template_row(EducationRowForm(), EDU_PREFIX, EDUCATION_FIELDS),
        family_template=_template_row(FamilyRowForm(), FAM_PREFIX, FAMILY_FIELDS),
        notice=notice,
        notice_digest=notice_digest(notice),
        hr_note=inv.hr_note,
        has_photo=bool(inv.photo_b64),
        errors=whole,
        agreed_correct=agreed,
        consent=consent,
        max_education=MAX_EDUCATION,
        max_family=MAX_FAMILY,
    )


def too_many_fields_outcome() -> SubmitOutcome:
    """The answer when the request had more fields than Django reads (the body was refused before the rules ran)."""
    return SubmitOutcome(code="too_large", errors={"body": [MSG_TOO_MANY_FIELDS]}, agreed=False, consent=False)


def _keep_draft(inv: SelfFormInvitation, answers: dict[str, Any]) -> None:
    """Saves what was posted, so a refused submit loses nothing. A draft that cannot be saved is ignored."""
    with suppress(AnswerErrors, SelfFormError):
        service.save_draft(inv, answers)


def submit(
    inv: SelfFormInvitation,
    answers: dict[str, Any],
    *,
    photo: UploadedFile | None,
    agreed: bool,
    consent: bool,
    notice_digest: str | None,
    body_size: int,
) -> SubmitOutcome:
    """The final submit, in the order of the Django view.

    A link that is closed (and not already sent) is answered `closed` before the body is looked at. A body over the
    cap is `bad_size` and stores nothing. A refused submit keeps the posted answers as a draft; the two ticks are
    cleared only when the consent text changed.
    """
    if inv.status != SelfFormStatus.SUBMITTED and not service.is_fillable(inv):
        return SubmitOutcome(code="closed", errors={}, agreed=False, consent=False)
    if body_size > MAX_BODY_BYTES:
        return SubmitOutcome(code="bad_size", errors={"body": [MSG_BODY_TOO_LARGE]}, agreed=False, consent=False)
    photo_b64 = ""
    errors: dict[str, list[str]] = {}
    try:
        if photo is not None:
            photo_b64 = store_photo(photo)
        service.submit(
            inv,
            answers,
            photo_b64=photo_b64,
            agreed_correct=agreed,
            consent=consent,
            notice_digest=notice_digest,
        )
    except AnswerErrors as exc:
        errors = exc.errors
    except NoticeChangedError as exc:
        errors = {"form": [str(exc)]}
        agreed = consent = False  # the ticks were for the text they read, not for the new one
    except SelfFormError as exc:
        # Refused because the form is no longer open: a repeated send (a double tap, or a second tab) that came after
        # an earlier one. Answer by the row as it is now: sent means done, anything else means closed.
        inv.refresh_from_db(fields=["status", "purged_at"])
        if inv.status == SelfFormStatus.SUBMITTED:
            return SubmitOutcome(code="done", errors={}, agreed=agreed, consent=consent)
        if not service.is_fillable(inv):
            return SubmitOutcome(code="closed", errors={}, agreed=agreed, consent=consent)
        errors = {"form": [str(exc)]}
    else:
        return SubmitOutcome(code="done", errors={}, agreed=agreed, consent=consent)
    _keep_draft(inv, answers)
    return SubmitOutcome(code="refused", errors=errors, agreed=agreed, consent=consent)


def save_draft_checked(inv: SelfFormInvitation, answers: dict[str, Any]) -> Literal["saved", "closed"]:
    """Keeps what the employee has typed so far. Raises AnswerErrors for a refused list or value (the 400 answer)."""
    if not service.is_fillable(inv):
        return "closed"
    try:
        service.save_draft(inv, answers)
    except SelfFormError:
        return "closed"
    return "saved"
