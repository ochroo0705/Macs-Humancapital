"""Firebird copy of migrations/0023_assistantsettings_proxy_url.py (same operation)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("assistant", "0012_proxy_provider"),
    ]

    operations = [
        migrations.AddField(
            model_name="assistantsettings",
            name="proxy_url",
            field=models.CharField(blank=True, max_length=200, verbose_name="Төв үйлчилгээний хаяг"),
        ),
    ]
