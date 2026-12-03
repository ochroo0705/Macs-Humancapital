"""Request-free service for the company settings page of the admin panel. This file holds the load half (load_company)
and the save half (save_company). Every call takes a User and plain values, never an HttpRequest. Rights come from
adminpanel.rights (the CompanySettings ModelAdmin). The form, its sections and its fields come from
employees.company_form, the one table the Django admin also uses."""

import posixpath
from collections.abc import Iterable
from typing import Any, Literal, TypedDict, cast

from accounts import modules
from accounts.audit import Category, record_safe
from accounts.models import User
from django import forms
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.admin.utils import construct_change_message
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.http import Http404
from employees import company_form
from employees.models import CompanySettings

from adminpanel.rights import NOT_FOUND_MESSAGE, can
from adminpanel.service import SaveResult

NEW_TITLE = "Байгууллагын тохиргоо"
SINGLETON_PK = 1

# The number boxes' limits, shared with the form's clean methods (employees.company_form).
# The page shows them as min and max.
NUMBER_RANGES: dict[str, tuple[int, int]] = {
    "soon_days": company_form.SOON_DAYS_RANGE,
    "selfform_retention_days": company_form.SELFFORM_RETENTION_DAYS_RANGE,
    "selfform_default_hours": company_form.SELFFORM_DEFAULT_HOURS_RANGE,
}

CompanyKind = Literal["text", "textarea", "number", "url", "checkbox", "choice", "multichoice", "file"]


class CompanyField(TypedDict):
    name: str
    label: str
    kind: CompanyKind
    required: bool
    help: str
    choices: list[tuple[str, str]]
    value: str | bool | list[str]
    min: int | None
    max: int | None


class CompanySection(TypedDict):
    key: str
    title: str
    description: str
    fields: list[CompanyField]


class ModuleInfo(TypedDict):
    key: str
    label: str
    description: str
    effects: list[str]
    on: bool


class CompanyFormOut(TypedDict):
    title: str
    sections: list[CompanySection]
    modules: list[ModuleInfo]
    has_logo: bool
    logo_name: str
    can_change: bool
    is_new: bool


def load_company(user: User) -> CompanyFormOut:
    """The company settings page: every section with its fields, the module switches, and the stored logo's name (never
    its address). With no row yet the page shows the model defaults and nothing is saved. A user who may not view the
    settings gets a 404; a user who may view but not change gets the same payload with can_change False."""
    if not can(user, CompanySettings, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    row = CompanySettings.objects.order_by("pk").first()
    instance = CompanySettings() if row is None else row
    form = company_form.class_for_panel()(instance=instance)
    logo_name = posixpath.basename(instance.letterhead_logo.name or "")
    return CompanyFormOut(
        title=NEW_TITLE if row is None else str(row),
        sections=[_section(section, form) for section in company_form.SECTIONS],
        modules=_modules(),
        has_logo=bool(logo_name),
        logo_name=logo_name,
        can_change=can(user, CompanySettings, "change", row),
        is_new=row is None,
    )


def save_company(
    user: User, values: dict[str, str | bool | list[str]], logo: UploadedFile | None, logo_clear: bool
) -> SaveResult:
    """Save the company settings page. The first save creates the one row (pk 1) and needs the change right only
    (CompanySettings has no add permission). A user who may not view the settings gets a 404, one who may not change
    them a PermissionDenied (403). An invalid form answers ok False and writes nothing. A valid one is saved in one
    transaction: the row, the module switches (only the ones named in values) and one LogEntry for the saving user.
    The module lines (module_switched) are record_safe, as in the Django admin: a failed convenience line does not undo
    a switch. The strict audit of a switch is the setting_changed line that set_state's row.save writes; if that fails,
    the whole save rolls back. The module cache is cleared after the transaction, committed or not."""
    if not can(user, CompanySettings, "view"):
        raise Http404(NOT_FOUND_MESSAGE)
    row = CompanySettings.objects.order_by("pk").first()
    if not can(user, CompanySettings, "change", row):
        raise PermissionDenied
    is_add = row is None

    form_class = company_form.class_for_panel()
    instance = CompanySettings(pk=SINGLETON_PK) if row is None else row
    files = {} if logo is None else {"letterhead_logo": logo}
    form = form_class(data=_form_data(form_class, values, logo_clear), files=files, instance=instance)
    if not form.is_valid():
        return SaveResult(
            ok=False,
            id=None,
            form_errors=[str(message) for message in form.non_field_errors()],
            field_errors={
                name: [str(message) for message in messages]
                for name, messages in form.errors.items()
                if name != NON_FIELD_ERRORS
            },
        )

    switches = {
        module.key: values[f"module_{module.key}"] is True
        for module in modules.MODULES
        if f"module_{module.key}" in values
    }
    # The cache is dropped before the read and after the block, so no uncommitted module state stays cached.
    modules.clear_cache()
    before = modules.state()
    try:
        with transaction.atomic():
            obj = form.save(commit=False)
            obj.save(force_insert=is_add)
            form.save_m2m()
            if switches:
                modules.set_state(switches)
            after = {**before, **switches}
            for module in modules.MODULES:
                if module.key not in switches or before[module.key] == after[module.key]:
                    continue
                now = after[module.key]
                record_safe(
                    Category.ACCESS,
                    "module_switched",
                    actor=user,
                    message=f"{module.label}: {'асаасан' if now else 'унтраасан'}",
                    target_type="module",
                    target_label=module.label,
                )
            LogEntry.objects.log_actions(
                user.pk,
                [obj],
                ADDITION if is_add else CHANGE,
                construct_change_message(form, None, is_add),
                single_object=True,
            )
    finally:
        modules.clear_cache()
    return SaveResult(ok=True, id=obj.pk, form_errors=[], field_errors={})


def _form_data(
    form_class: type[forms.ModelForm],  # type: ignore[type-arg]
    values: dict[str, str | bool | list[str]],
    logo_clear: bool,
) -> dict[str, Any]:
    """The POST-style data for the form, as a browser would send it: a checkbox is "on" or absent, a list is repeated
    keys, numbers and text are typed text. The module switches and the logo travel apart, so they are left out here;
    names outside the form are ignored. «Clear the logo» uses Django's clearable-file name, letterhead_logo-clear."""
    data: dict[str, Any] = {}
    for name, field in form_class.base_fields.items():
        if name in company_form.MODULE_FIELDS or name == "letterhead_logo":
            continue
        raw = values.get(name)
        if isinstance(field, forms.BooleanField):
            if raw is True:
                data[name] = "on"
        elif isinstance(field, forms.MultipleChoiceField):
            data[name] = [str(item) for item in raw] if isinstance(raw, list) else []
        else:
            data[name] = "" if raw is None else str(raw)
    if logo_clear:
        data["letterhead_logo-clear"] = "on"
    return data


def _section(section: company_form.Section, form: forms.BaseForm) -> CompanySection:
    """One section; the module switches are left out of the fields (they travel in the modules list)."""
    fields = [_field(name, form) for name in section.fields if name not in company_form.MODULE_FIELDS]
    return CompanySection(
        key=section.key,
        title=section.title or "",
        description=section.description,
        fields=fields,
    )


def _field(name: str, form: forms.BaseForm) -> CompanyField:
    bound = form[name]
    field = bound.field
    kind = _kind(field)
    low, high = NUMBER_RANGES.get(name, (None, None))
    choices: list[tuple[str, str]] = []
    if isinstance(field, forms.ChoiceField):
        pairs = cast(Iterable[tuple[Any, Any]], field.choices)
        choices = [(str(value), str(label)) for value, label in pairs]
    return CompanyField(
        name=name,
        label=str(field.label or name),
        kind=kind,
        required=bool(field.required),
        help=str(field.help_text or ""),
        choices=choices,
        value=_value(bound.value(), kind),
        min=low if kind == "number" else None,
        max=high if kind == "number" else None,
    )


def _kind(field: forms.Field) -> CompanyKind:
    if isinstance(field, forms.FileField):
        return "file"
    if isinstance(field, forms.BooleanField):
        return "checkbox"
    if isinstance(field, forms.MultipleChoiceField):
        return "multichoice"
    if isinstance(field, forms.ChoiceField):
        return "choice"
    if isinstance(field, forms.URLField):
        return "url"
    if isinstance(field, (forms.IntegerField, forms.DecimalField, forms.FloatField)):
        return "number"
    if isinstance(field.widget, forms.Textarea):
        return "textarea"
    return "text"


def _value(raw: Any, kind: CompanyKind) -> str | bool | list[str]:
    if kind == "checkbox":
        return bool(raw)
    if kind == "multichoice":
        return [str(item) for item in (raw or [])]
    if kind == "file" or raw is None:
        return ""
    return str(raw)


def _modules() -> list[ModuleInfo]:
    current = modules.state()
    return [
        ModuleInfo(
            key=module.key,
            label=module.label,
            description=module.description,
            effects=list(module.effects),
            on=current[module.key],
        )
        for module in modules.MODULES
    ]
