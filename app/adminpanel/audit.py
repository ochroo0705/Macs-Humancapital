"""Writes the admin panel's audit rows (AdminAction). Replaces the Django admin's LogEntry.objects.log_actions and
construct_change_message, which the panel used before the Django admin was removed (P4).

The services call these inside their own transaction, so a row is saved or rolled back together with the change it
describes."""

from accounts.models import User
from django import forms
from django.contrib.contenttypes.models import ContentType
from django.db.models import Model
from django.utils import translation
from django.utils.text import capfirst

from adminpanel.models import ADDITION, CHANGE, DELETION, AdminAction

__all__ = ["ADDITION", "CHANGE", "DELETION", "change_message", "log_action"]


def log_action(user: User, obj: Model, flag: int, message: str = "") -> AdminAction:
    """One audit row for `user` acting on `obj`. `flag` is ADDITION, CHANGE or DELETION. The object's text is kept
    short (200 characters), and the row never holds a password or key: callers pass only the message they built."""
    return AdminAction.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(obj),
        object_id=str(obj.pk),
        object_repr=str(obj)[:200],
        action_flag=flag,
        change_message=message,
    )


def change_message(form: forms.BaseForm | None, added: bool = False) -> str:
    """The plain-text message for a saved form: "Added." for a new row, otherwise the labels of the changed fields.
    Labels are stored untranslated, as Django stored them, and never a field's value (so no secret reaches the log).
    An unchanged row gives an empty message."""
    if added:
        return "Added."
    if form is None:
        return ""
    # changed_data is read before translations are off: localised fields (dates) compare in the active locale.
    changed = [name for name in form.changed_data if name in form.fields]
    with translation.override(None):
        labels = [_label(form, name) for name in changed]
    if not labels:
        return ""
    return "Changed: " + ", ".join(labels) + "."


def _label(form: forms.BaseForm, name: str) -> str:
    label = form.fields[name].label
    return str(label) if label else capfirst(name)
