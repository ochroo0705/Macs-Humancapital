"""Field metadata for the admin panel's generic forms: one FieldMeta per field, in the spec's order, with the kind the
React form draws. Editable models read their metadata from a bound ModelForm (fields_of). Read-only models are never
built through a ModelForm, because their spec lists non-editable fields such as created_at: readonly_fields_of reads
the model fields and the instance's values instead."""

import datetime
import json
from typing import Any, Literal, TypedDict

from django import forms
from django.db import models
from django.utils.text import capfirst

from adminpanel.registry import AdminSpec

Kind = Literal["text", "textarea", "number", "date", "datetime", "checkbox", "choice", "json", "email"]

# Shown as the empty first choice of a select (a first draft; listed in the ledger).
BLANK_CHOICE_LABEL = "—"


class FieldMeta(TypedDict):
    name: str
    label: str
    kind: Kind
    required: bool
    help: str
    choices: list[tuple[str, str]]
    value: str
    readonly: bool


def fields_of(form: forms.BaseForm, spec: AdminSpec, readonly: bool) -> list[FieldMeta]:
    """FieldMeta for each name in spec.fields, read from a bound or unbound form. The value is the form's current
    value: the typed text when the form is bound (so an invalid JSON stays as typed)."""
    out: list[FieldMeta] = []
    for name in spec.fields:
        bound = form[name]
        field = bound.field
        kind = _kind_of_form_field(field)
        choices = _choice_list(field.choices, field.required) if kind == "choice" else []
        out.append(
            FieldMeta(
                name=name,
                label=str(field.label or name),
                kind=kind,
                required=bool(field.required),
                help=str(field.help_text or ""),
                choices=choices,
                value=_value_text(bound.value(), kind),
                readonly=readonly,
            )
        )
    return out


def related_text(instance: models.Model, field: models.Field) -> str:
    """The text of a foreign key: the related row's str(), "" when there is none. Used for list cells and read-only form
    values, so a foreign key never shows its id. The related row must be selected with the instance (select_related)
    or it is read with one more query."""
    related = getattr(instance, field.name)
    return "" if related is None else str(related)


def readonly_fields_of(spec: AdminSpec, instance: models.Model) -> list[FieldMeta]:
    """FieldMeta for a read-only model: every field readonly, kind and label from the model field, value from the
    instance. No ModelForm is built, so non-editable fields (created_at) are allowed."""
    out: list[FieldMeta] = []
    for name in spec.fields:
        model_field = spec.model._meta.get_field(name)
        kind = _kind_of_model_field(model_field)
        choices = _choice_list(model_field.flatchoices, required=False) if kind == "choice" else []
        if model_field.many_to_one:
            value = related_text(instance, model_field)
        else:
            value = _value_text(getattr(instance, model_field.attname), kind)
        out.append(
            FieldMeta(
                name=name,
                label=capfirst(str(model_field.verbose_name)),
                kind=kind,
                required=False,
                help=str(model_field.help_text or ""),
                choices=choices,
                value=value,
                readonly=True,
            )
        )
    return out


def _kind_of_form_field(field: forms.Field) -> Kind:
    if isinstance(field, forms.DateTimeField):
        return "datetime"
    if isinstance(field, forms.DateField):
        return "date"
    if isinstance(field, forms.BooleanField):
        return "checkbox"
    if isinstance(field, forms.ChoiceField):
        return "choice"
    if isinstance(field, forms.JSONField):
        return "json"
    if isinstance(field, forms.EmailField):
        return "email"
    if isinstance(field, (forms.IntegerField, forms.DecimalField, forms.FloatField)):
        return "number"
    if isinstance(field.widget, forms.Textarea):
        return "textarea"
    return "text"


def _kind_of_model_field(field: models.Field) -> Kind:
    if field.choices:
        return "choice"
    if isinstance(field, models.DateTimeField):
        return "datetime"
    if isinstance(field, models.DateField):
        return "date"
    if isinstance(field, models.BooleanField):
        return "checkbox"
    if isinstance(field, models.JSONField):
        return "json"
    if isinstance(field, models.EmailField):
        return "email"
    if isinstance(field, (models.IntegerField, models.DecimalField, models.FloatField)):
        return "number"
    if isinstance(field, models.TextField):
        return "textarea"
    return "text"


def _choice_list(pairs: Any, required: bool) -> list[tuple[str, str]]:
    """The choices as (value, label) text, with the blank choice first when the field is not required."""
    out = [(str(value), str(label)) for value, label in pairs]
    if out and out[0][0] == "":
        out[0] = ("", BLANK_CHOICE_LABEL)
    elif not required:
        out.insert(0, ("", BLANK_CHOICE_LABEL))
    return out


def _value_text(raw: Any, kind: Kind) -> str:
    """The value as text for the React form: JSON pretty-printed, checkboxes as "true"/"false", dates as ISO."""
    if kind == "checkbox":
        return "true" if raw else "false"
    if raw is None:
        return ""
    if kind == "json":
        if isinstance(raw, str):
            return raw  # typed text kept, including invalid JSON on a bound form
        return json.dumps(raw, ensure_ascii=False, indent=2)
    if isinstance(raw, datetime.date):
        return raw.isoformat()
    return str(raw)
