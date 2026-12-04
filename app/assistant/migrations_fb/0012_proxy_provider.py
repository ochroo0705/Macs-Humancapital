"""Firebird copy of migrations/0022_proxy_provider.py (same operation, same choices)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("assistant", "0011_use_assistant_permission"),
    ]

    operations = [
        migrations.AlterField(
            model_name="assistantsettings",
            name="provider",
            field=models.CharField(
                blank=True,
                choices=[
                    ("claude", "Claude (Anthropic)"),
                    ("gemini", "Gemini (Google)"),
                    ("deepseek", "DeepSeek"),
                    ("groq", "Groq"),
                    ("proxy", "MACS AI (төв үйлчилгээ)"),
                ],
                max_length=20,
                verbose_name="Үйлчилгээ үзүүлэгч",
            ),
        ),
    ]
