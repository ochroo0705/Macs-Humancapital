"""Copies the rows of django.contrib.admin's LogEntry into AdminAction (the panel's own audit table).

Ordering: the copy runs after admin's 0003 while django.contrib.admin is installed, so the LogEntry rows are in the
migration state. When admin is not installed (P4 removed it) there is no dependency; copy_logentries then reads the raw
django_admin_log table if it exists, and does nothing when it does not. A dependency on a removed app would stop
`migrate`. The reverse is a no-op: the copied rows stay."""

from django.conf import settings
from django.db import migrations

from adminpanel.logentry_copy import copy_logentries


def forward(apps, schema_editor):
    copy_logentries(apps, schema_editor)


_DEPENDENCIES = [("adminpanel", "0001_initial")]
if "django.contrib.admin" in settings.INSTALLED_APPS:
    _DEPENDENCIES.append(("admin", "0003_logentry_add_action_flag_choices"))


class Migration(migrations.Migration):
    dependencies = _DEPENDENCIES

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
