# Written for X3 (matching runs after a save; failed runs are retried)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reports", "0004_hidden_by_moderator"),
    ]

    operations = [
        migrations.AddField(
            model_name="report",
            name="needs_matching",
            field=models.BooleanField(
                default=False,
                help_text="Matching still has to run for this report (X3, ER5)",
            ),
        ),
    ]
