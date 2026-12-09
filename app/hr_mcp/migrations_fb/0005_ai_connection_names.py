from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('hr_mcp', '0004_mcp_verbose_names'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='mcpcall',
            options={'verbose_name': 'AI холболтын дуудлага', 'verbose_name_plural': 'AI холболтын дуудлагын түүх'},
        ),
        migrations.AlterModelOptions(
            name='mcptoken',
            options={'verbose_name': 'AI холболтын токен', 'verbose_name_plural': 'AI холболтын токенууд'},
        ),
    ]
