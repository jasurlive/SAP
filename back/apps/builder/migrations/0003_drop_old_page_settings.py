# after records copied their formatted numbers (records 0002), the old settings go
import django.db.models.deletion
from django.db import migrations, models

import apps.builder.models


class Migration(migrations.Migration):
    dependencies = [("builder", "0002_workflow_rules_numbering"), ("records", "0002_status_keys_number_text")]

    operations = [
        migrations.RemoveField(model_name="page", name="number_prefix"),
        migrations.RemoveField(model_name="page", name="workflow_enabled"),
        migrations.AlterField(
            model_name="page", name="status_profile",
            field=models.ForeignKey(default=apps.builder.models.default_profile_id, on_delete=django.db.models.deletion.PROTECT, related_name="pages", to="builder.statusprofile"),
        ),
    ]
