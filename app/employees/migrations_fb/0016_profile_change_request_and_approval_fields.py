"""The own-info edit (spec own-info-edit), for the Firebird initial set.

The same operations as the PostgreSQL 0040_profile_change_request_and_approval_fields: the approval list on
CompanySettings and the ProfileChangeRequest model. Firebird cannot create the partial unique index of
one_open_profile_request, so it is emulated (infohr_firebird.emulated.EMULATED) by a UNIQUE index over a COMPUTED BY
expression, created here and dropped on reverse.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from infohr_firebird.emulated import EMULATED, create_sql, drop_sql

import employees.models

RULE = "one_open_profile_request"


def create_emulated(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "firebird":
        return
    model = apps.get_model("employees", "ProfileChangeRequest")
    table = connection.ops.quote_name(model._meta.db_table)
    schema_editor.execute(create_sql(table, EMULATED[RULE]))


def drop_emulated(apps, schema_editor):
    if schema_editor.connection.vendor != "firebird":
        return
    schema_editor.execute(drop_sql(EMULATED[RULE]))


class Migration(migrations.Migration):
    dependencies = [
        ("employees", "0015_number_pending_orders"),
        ("macs", "0025_department_parent"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="companysettings",
            name="self_edit_approval_fields",
            field=models.JSONField(
                default=employees.models.default_approval_fields,
                verbose_name="Баталгаажуулалт шаардах талбарууд",
            ),
        ),
        migrations.CreateModel(
            name="ProfileChangeRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("values", models.JSONField(db_column="new_values", default=dict, verbose_name="Шинэ утгууд")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Хүлээгдэж буй"),
                            ("approved", "Батлагдсан"),
                            ("rejected", "Татгалзсан"),
                            ("withdrawn", "Цуцалсан"),
                        ],
                        default="pending",
                        max_length=10,
                        verbose_name="Төлөв",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Үүсгэсэн огноо")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Шинэчилсэн огноо")),
                ("decided_at", models.DateTimeField(blank=True, null=True, verbose_name="Шийдвэрлсэн огноо")),
                ("note", models.CharField(blank=True, max_length=200, verbose_name="Тэмдэглэл")),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Шийдвэрлсэн хэрэглэгч",
                    ),
                ),
                (
                    "employee",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="profile_requests",
                        to="macs.employee",
                        verbose_name="Ажилтан",
                    ),
                ),
                (
                    "requester",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Хүсэлт гаргасан хэрэглэгч",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("status", "pending")),
                        fields=("employee",),
                        name=RULE,
                    )
                ],
            },
        ),
        migrations.RunPython(create_emulated, drop_emulated),
    ]
