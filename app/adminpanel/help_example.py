"""Request-free service for the correction form (HelpExample) of the admin panel: load_help_example and
save_help_example. Every call takes a User and plain values, never an HttpRequest. Rights come from adminpanel.rights
(the HelpExample ModelAdmin). The form is assistant.forms.HelpExampleForm, the one the Django admin uses; the read-only
block mirrors HelpExampleAdmin (name warning, asker's entries, source, audit). There is no delete: a correction is
switched off with `active`."""

from typing import Any, TypedDict

from accounts.models import User
from assistant import learning
from assistant.entries import ENTRY_BY_KEY
from assistant.forms import HelpExampleForm
from assistant.models import HelpExample, HelpQuestion
from assistant.review import name_warning_text
from django import forms
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.db import transaction
from django.http import Http404

from adminpanel.fields import FieldMeta, _kind_of_form_field, _value_text
from adminpanel.rights import NOT_FOUND_MESSAGE, can
from adminpanel.service import ADD_TITLE, SaveResult

# The form's fields in order (HelpExampleForm.Meta.fields). `source` is the hidden link back to the question log.
FORM_FIELDS = ("question", "entry", "expected", "kind", "active", "source")
EMPTY = "—"  # the empty value of the read-only block, as HelpExampleAdmin shows it
MAX_PK = 2**63 - 1


class HelpExampleReadonly(TypedDict):
    name_warning: str
    asker_entries: str
    source_label: str
    source_id: int | None
    created_by: str
    created_at: str
    changed_at: str


class HelpExampleFormOut(TypedDict):
    id: int | None
    title: str
    fields: list[FieldMeta]
    readonly: HelpExampleReadonly
    can_change: bool
    is_new: bool


class HelpExampleSaveOut(SaveResult):
    """A save result, plus the name warning shown after a save ("" when the question names no employee)."""

    warning: str


def load_help_example(user: User, pk: int | None, source: int | str | None = None) -> HelpExampleFormOut:
    """The correction form for one row, or the add form when pk is None. The add form needs the add right and may be
    prefilled from a question in the log (`source`, a pk; a bad or unknown one is ignored, as Django does). A row the
    user may view but not change is shown read-only. A hidden model or an unknown row is a 404."""
    if not can(user, HelpExample, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    if pk is None:
        if not can(user, HelpExample, "add"):
            raise PermissionDenied
        form = HelpExampleForm(initial=_prefill(source))
        can_change = True  # the add right was checked above; saving a new row needs only that
    else:
        row = HelpExample.objects.filter(pk=pk).first()
        if row is None:
            raise Http404(NOT_FOUND_MESSAGE)
        form = HelpExampleForm(instance=row)
        can_change = can(user, HelpExample, "change", row)
    instance = form.instance
    return HelpExampleFormOut(
        id=instance.pk,
        title=ADD_TITLE if instance.pk is None else str(instance),
        fields=[_field(form, name, readonly=not can_change) for name in FORM_FIELDS],
        readonly=_readonly(instance),
        can_change=can_change,
        is_new=instance.pk is None,
    )


def save_help_example(user: User, pk: int | None, values: dict[str, str | bool]) -> HelpExampleSaveOut:
    """Save one correction. pk None is an add (needs the add right; the new row's created_by is `user`); a pk is an edit
    (needs the change right). A hidden model is a 404. An invalid form (including `learning.check` problems, shown as
    form errors) answers ok False and writes nothing. A valid one is saved with one LogEntry for `user`, and the answer
    carries the name warning for the saved question."""
    if not can(user, HelpExample, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    is_add = pk is None
    row: HelpExample | None = None
    if is_add:
        if not can(user, HelpExample, "add"):
            raise PermissionDenied
    else:
        row = HelpExample.objects.filter(pk=pk).first()
        if row is None:
            raise Http404(NOT_FOUND_MESSAGE)
        if not can(user, HelpExample, "change", row):
            raise PermissionDenied

    form = HelpExampleForm(data=_bound_data(values), instance=HelpExample() if row is None else row)
    if not form.is_valid():
        return HelpExampleSaveOut(
            ok=False,
            id=None,
            form_errors=[str(message) for message in form.non_field_errors()],
            field_errors={
                name: [str(message) for message in messages]
                for name, messages in form.errors.items()
                if name != NON_FIELD_ERRORS
            },
            warning="",
        )

    with transaction.atomic():
        obj = form.save(commit=False)
        if is_add:
            obj.created_by = user
        obj.save(force_insert=is_add)
        form.save_m2m()
        LogEntry.objects.log_actions(
            user.pk,
            [obj],
            ADDITION if is_add else CHANGE,
            construct_change_message(form, None, is_add),
            single_object=True,
        )
    hits = learning.name_hits(obj.question)
    return HelpExampleSaveOut(
        ok=True,
        id=obj.pk,
        form_errors=[],
        field_errors={},
        warning=name_warning_text(hits) if hits else "",
    )


def _prefill(source: int | str | None) -> dict[str, Any]:
    """Django's get_changeform_initial_data: the question and entry the asker saw, as a new active example, linked to
    the log row. A source that is not a known question's pk gives no prefill."""
    pk = _source_pk(source)
    if pk is None:
        return {}
    question = HelpQuestion.objects.filter(pk=pk).first()
    if question is None:
        return {}
    return {
        "question": question.question,
        "entry": question.entry,
        "kind": "example",
        "active": True,
        "source": question.pk,
    }


def _source_pk(source: int | str | None) -> int | None:
    """The source as a pk, or None when it is not a plain positive whole number in range."""
    if isinstance(source, int):
        number = source
    elif isinstance(source, str) and source.isdecimal():
        number = int(source)
    else:
        return None
    return number if 0 < number <= MAX_PK else None


def _field(form: forms.BaseForm, name: str, readonly: bool) -> FieldMeta:
    """One form field as the React form draws it. The hidden `source` link is a text value, not a choice of every
    question; the other choices are the form's own (the entry list includes its blank answer)."""
    bound = form[name]
    field = bound.field
    if name == "source":
        kind = "text"
        choices: list[tuple[str, str]] = []
    else:
        kind = _kind_of_form_field(field)
        choices = [(str(value), str(label)) for value, label in field.choices] if kind == "choice" else []
    return FieldMeta(
        name=name,
        label=str(field.label or name),
        kind=kind,
        required=bool(field.required),
        help=str(field.help_text or ""),
        choices=choices,
        value=_value_text(bound.value(), kind),
        readonly=readonly,
    )


def _readonly(row: HelpExample) -> HelpExampleReadonly:
    """The read-only block, worked out as HelpExampleAdmin works it out (the same texts)."""
    hits = learning.name_hits(row.question)
    return HelpExampleReadonly(
        name_warning=name_warning_text(hits) if hits else EMPTY,
        asker_entries=_asker_entries(row),
        source_label=EMPTY if row.source_id is None else f"Асуулт #{row.source_id}",
        source_id=row.source_id,
        created_by=EMPTY if row.created_by_id is None else str(row.created_by),
        created_at=_value_text(row.created_at, "datetime") or EMPTY,
        changed_at=_value_text(row.changed_at, "datetime") or EMPTY,
    )


def _asker_entries(row: HelpExample) -> str:
    """The entries the asker was allowed to see, named (HelpExampleAdmin.asker_entries)."""
    source = row.source
    if source is None:
        return EMPTY
    titles = [ENTRY_BY_KEY[key].title for key in source.allowed.split(",") if key in ENTRY_BY_KEY]
    if not titles:
        return EMPTY
    return "Асуусан хүнд боломжтой байсан: " + ", ".join(titles)


def _bound_data(values: dict[str, str | bool]) -> dict[str, str]:
    """The POST-style data for the form: a checkbox is "on" or left out, as a browser sends it; names outside
    FORM_FIELDS are ignored."""
    data: dict[str, str] = {}
    for name in FORM_FIELDS:
        raw = values.get(name, "")
        if name == "active":
            if raw in (True, "true", "on"):
                data[name] = "on"
        else:
            data[name] = str(raw)
    return data
