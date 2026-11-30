"""Order attachments (order-attachments, Task 2): the OrderAttachment table for the Firebird initial set.

The same operation as the PostgreSQL 0041_orderattachment, written for the Firebird initial set. Column names are
checked against infohr_firebird.reserved (none of order_id, original_name, uploaded_by or uploaded_at is reserved).
The migration is atomic: it has no data step; existing HrOrder.file values stay the signed copies and are not moved.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import employees.models


class Migration(migrations.Migration):
    dependencies = [
        ("employees", "0016_profile_change_request_and_approval_fields"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="OrderAttachment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "file",
                    models.FileField(
                        storage=employees.models.order_storage,
                        upload_to="%Y/attachments/",
                        verbose_name="Хавсралтын файл",
                    ),
                ),
                ("original_name", models.CharField(max_length=200, verbose_name="Файлын нэр")),
                ("uploaded_at", models.DateTimeField(auto_now_add=True, verbose_name="Хавсаргасан огноо")),
                (
                    "order",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attachments",
                        to="employees.hrorder",
                        verbose_name="Тушаал",
                    ),
                ),
                (
                    "uploaded_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Хавсаргасан хэрэглэгч",
                    ),
                ),
            ],
            options={
                "verbose_name": "Тушаалын хавсралт",
                "verbose_name_plural": "Тушаалын хавсралтууд",
                "ordering": ["uploaded_at", "pk"],
            },
        ),
    ]
