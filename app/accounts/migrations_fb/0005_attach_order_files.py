from typing import Any

from django.db import migrations

# Firebird copy of accounts/migrations/0014_attach_order_files.py (same operations, same frozen values). Hand-written:
# not yet run against a Firebird database.
CODENAME = "attach_order_files"
NAME = "Тушаалд файл хавсаргах"


def grant_admin_and_hr(apps: Any, schema_editor: Any) -> None:
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ct, _ = ContentType.objects.get_or_create(app_label="accounts", model="user")
    # Permission rows of a new Meta permission are created after all migrations; create it here too.
    perm, _ = Permission.objects.get_or_create(codename=CODENAME, content_type=ct, defaults={"name": NAME})
    # Admin and HR (roles.DEFAULT_SWITCHES); a missing group (fresh or edited database) is skipped.
    for group in Group.objects.filter(name__in=["Admin", "HR"]):
        group.permissions.add(perm)


def revoke_admin_and_hr(apps: Any, schema_editor: Any) -> None:
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    perm = Permission.objects.filter(codename=CODENAME, content_type__app_label="accounts").first()
    for group in Group.objects.filter(name__in=["Admin", "HR"]):
        if perm is not None:
            group.permissions.remove(perm)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_sign_orders"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]
    operations = [
        migrations.AlterModelOptions(
            name="user",
            options={
                "permissions": [
                    ("approve_leave", "Чөлөө, амралт батлах"),
                    ("issue_orders", "Тушаал гаргах / баталгаажуулах"),
                    ("export_lists", "Жагсаалтыг Excel рүү гаргах"),
                    ("view_audit", "Үйл ажиллагааны бүртгэл харах"),
                    ("sign_orders", "Тушаалд дэлгэц дээр гарын үсэг зурах"),
                    ("attach_order_files", "Тушаалд файл хавсаргах"),
                ],
                "verbose_name": "user",
                "verbose_name_plural": "users",
            },
        ),
        migrations.RunPython(grant_admin_and_hr, revoke_admin_and_hr),
    ]
