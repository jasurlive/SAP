# statuses are keys of the page's status profile (no fixed choices); each record keeps its formatted number
from django.db import migrations, models


def copy_numbers(apps, schema_editor):
    Record = apps.get_model("records", "Record")
    batch = []
    for record in Record.objects.select_related("page").iterator(chunk_size=500):
        record.number_text = f"{record.page.number_prefix}{record.number:05d}"
        batch.append(record)
        if len(batch) == 500:
            Record.objects.bulk_update(batch, ["number_text"])
            batch = []
    Record.objects.bulk_update(batch, ["number_text"])


class Migration(migrations.Migration):
    dependencies = [("records", "0001_initial"), ("builder", "0002_workflow_rules_numbering")]

    operations = [
        migrations.AlterField(model_name="record", name="status", field=models.CharField(max_length=50)),
        migrations.AddField(model_name="record", name="number_text", field=models.CharField(default="", max_length=40), preserve_default=False),
        migrations.RunPython(copy_numbers, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="record",
            constraint=models.UniqueConstraint(fields=("page", "number_text"), name="unique_record_number_text_per_page"),
        ),
        migrations.CreateModel(
            name="NumberCounter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("period", models.CharField(blank=True, max_length=7)),
                ("next_value", models.PositiveBigIntegerField(default=1)),
                ("page", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="number_counters", to="builder.page")),
            ],
        ),
        migrations.AddConstraint(
            model_name="numbercounter",
            constraint=models.UniqueConstraint(fields=("page", "period"), name="unique_counter_per_page_period"),
        ),
    ]
