"""The permission «Туслах ашиглах» (assistant.use_assistant): it opens the workspace. Admin, HR and Accountant get it
now, so they keep what they had; Employee and Auditor do not (an Admin can tick it on the role form)."""

from typing import Any

from django.db import migrations

# Frozen copy (accounts.roles.DEFAULT_ASSISTANT_PERMS) at the time of this migration.
CODENAME = "use_assistant"
NAME = "Туслах ашиглах"
GROUPS = ["Admin", "HR", "Accountant"]


def grant(apps: Any, schema_editor: Any) -> None:
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ct, _ = ContentType.objects.get_or_create(app_label="assistant", model="workspacetab")
    # Permission rows of a new Meta permission are created after all migrations; create it here too.
    perm, _ = Permission.objects.get_or_create(codename=CODENAME, content_type=ct, defaults={"name": NAME})
    for group in Group.objects.filter(name__in=GROUPS):  # a missing group (fresh or edited database) is skipped
        group.permissions.add(perm)


def revoke(apps: Any, schema_editor: Any) -> None:
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    perm = Permission.objects.filter(codename=CODENAME, content_type__app_label="assistant").first()
    if perm is not None:
        for group in Group.objects.filter(name__in=GROUPS):
            group.permissions.remove(perm)


class Migration(migrations.Migration):
    dependencies = [
        ("assistant", "0020_workspaceversion_chart"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]
    operations = [
        migrations.AlterModelOptions(
            name="workspacetab",
            options={
                "ordering": ["created_at"],
                "permissions": [("use_assistant", "Туслах ашиглах")],
                "verbose_name": "Ажлын хуудасны таб",
                "verbose_name_plural": "Ажлын хуудасны табууд",
            },
        ),
        migrations.RunPython(grant, revoke),
    ]
