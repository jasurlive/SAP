# Statuses, transitions, numbering and conditions become data. Today's behaviour is rebuilt as data:
# pages without workflow get the "simple" profile, pages with it the "approval" profile (same statuses,
# moves, labels and roles as the old hard-coded Record.TRANSITIONS); number_prefix becomes a pattern.
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

KEY = django.core.validators.RegexValidator("^[a-z][a-z0-9_]{0,49}$", "Start with a letter; use lowercase letters, digits and _.")
COLOR = django.core.validators.RegexValidator("^#[0-9a-fA-F]{6}$", "Use a colour like #3f9a63.")

SYSTEM_PROFILES = [
    {
        "key": "simple", "label": "Simple", "description": "One status, no approval.",
        "statuses": [
            {"key": "active", "label": "Active", "category": "active", "color": "#2f6fd1", "is_initial": True},
        ],
        "transitions": [],
    },
    {
        "key": "approval", "label": "Approval", "description": "Draft, submitted, approved or rejected.",
        "statuses": [
            {"key": "draft", "label": "Draft", "category": "open", "color": "#7c8591", "is_initial": True},
            {"key": "submitted", "label": "Submitted", "category": "active", "color": "#c98a12", "owner_can_edit": False},
            {"key": "approved", "label": "Approved", "category": "done", "color": "#2f8a55", "owner_can_edit": False,
             "locks_record": True, "allow_delete": False},
            {"key": "rejected", "label": "Rejected", "category": "cancelled", "color": "#d14343"},
        ],
        "transitions": [
            {"key": "submit", "label": "Submit", "source": "draft", "target": "submitted", "owner_only": True, "style": "primary", "validate": True},
            {"key": "approve", "label": "Approve", "source": "submitted", "target": "approved", "min_role": "manager", "style": "primary", "validate": True},
            {"key": "reject", "label": "Reject", "source": "submitted", "target": "rejected", "min_role": "manager", "require_note": True, "style": "danger"},
            {"key": "withdraw", "label": "Withdraw", "source": "submitted", "target": "draft", "owner_only": True},
            {"key": "reopen", "label": "Reopen", "source": "rejected", "target": "draft", "owner_only": True},
            {"key": "reopen_approved", "label": "Reopen", "source": "approved", "target": "draft", "min_role": "admin"},
        ],
    },
]


def create_profiles(apps, schema_editor):
    StatusProfile = apps.get_model("builder", "StatusProfile")
    Status = apps.get_model("builder", "Status")
    Transition = apps.get_model("builder", "Transition")
    Page = apps.get_model("builder", "Page")

    profiles = {}
    for spec in SYSTEM_PROFILES:
        profile = StatusProfile.objects.create(key=spec["key"], label=spec["label"], description=spec["description"], is_system=True)
        statuses = {}
        for position, s in enumerate(spec["statuses"]):
            statuses[s["key"]] = Status.objects.create(profile=profile, position=position, **s)
        for position, t in enumerate(spec["transitions"]):
            t = dict(t)
            source, target = t.pop("source"), t.pop("target")
            Transition.objects.create(profile=profile, position=position, source=statuses[source], target=statuses[target], **t)
        profiles[spec["key"]] = profile

    for page in Page.objects.all():
        page.status_profile = profiles["approval" if page.workflow_enabled else "simple"]
        page.number_pattern = page.number_prefix.replace("{", "").replace("}", "") + "{seq:5}"
        page.save(update_fields=["status_profile", "number_pattern"])


class Migration(migrations.Migration):
    dependencies = [("builder", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="StatusProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("updated", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=50, unique=True, validators=[KEY])),
                ("label", models.CharField(max_length=80)),
                ("description", models.CharField(blank=True, max_length=300)),
                ("is_system", models.BooleanField(default=False, help_text="Shipped with the platform: editable, not deletable")),
            ],
            options={"ordering": ["-is_system", "label"]},
        ),
        migrations.CreateModel(
            name="Status",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(help_text="Stored on records; fixed once records use it", max_length=50, validators=[KEY])),
                ("label", models.CharField(max_length=80)),
                ("category", models.CharField(choices=[("open", "Open (being prepared)"), ("active", "In progress / waiting"), ("done", "Done"), ("cancelled", "Cancelled")], default="open", max_length=10)),
                ("color", models.CharField(default="#888888", max_length=7, validators=[COLOR])),
                ("is_initial", models.BooleanField(default=False, help_text="New records start here; exactly one per profile")),
                ("owner_can_edit", models.BooleanField(default=True, help_text="The record's creator may still edit it")),
                ("locks_record", models.BooleanField(default=False, help_text="Nobody edits; only transitions move it on")),
                ("allow_delete", models.BooleanField(default=True, help_text="Owners and managers may delete; otherwise only admins")),
                ("editable_fields", models.JSONField(blank=True, default=list, help_text="[] = every field; else only these keys")),
                ("position", models.PositiveIntegerField(default=0)),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="statuses", to="builder.statusprofile")),
            ],
            options={"ordering": ["position", "id"]},
        ),
        migrations.AddConstraint(
            model_name="status",
            constraint=models.UniqueConstraint(fields=("profile", "key"), name="unique_status_key_per_profile"),
        ),
        migrations.CreateModel(
            name="Transition",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=50, validators=[KEY])),
                ("label", models.CharField(max_length=80)),
                ("min_role", models.CharField(default="member", help_text="member | manager | admin", max_length=10)),
                ("owner_only", models.BooleanField(default=False, help_text="Members may run it on their own records only (managers always may)")),
                ("condition", models.TextField(blank=True, help_text="Expression; the move is offered only when it is true")),
                ("require_note", models.BooleanField(default=False)),
                ("required_fields", models.JSONField(blank=True, default=list)),
                ("validate", models.BooleanField(default=False, help_text="Check every field and rule again before moving")),
                ("confirm_text", models.CharField(blank=True, max_length=200)),
                ("style", models.CharField(choices=[("default", "Normal"), ("primary", "Primary"), ("danger", "Danger")], default="default", max_length=10)),
                ("position", models.PositiveIntegerField(default=0)),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transitions", to="builder.statusprofile")),
                ("source", models.ForeignKey(blank=True, help_text="Empty = from any status", null=True, on_delete=django.db.models.deletion.CASCADE, related_name="+", to="builder.status")),
                ("target", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="builder.status")),
            ],
            options={"ordering": ["position", "id"]},
        ),
        migrations.AddConstraint(
            model_name="transition",
            constraint=models.UniqueConstraint(fields=("profile", "key"), name="unique_transition_key_per_profile"),
        ),
        migrations.CreateModel(
            name="Rule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("updated", models.DateTimeField(auto_now=True)),
                ("condition", models.TextField(help_text="Must be TRUE for the record to be valid, e.g. delivery_date >= order_date")),
                ("message", models.CharField(max_length=200)),
                ("field_key", models.CharField(blank=True, help_text="Show the error next to this field; empty = top of the form", max_length=50)),
                ("applies_on", models.JSONField(blank=True, default=list, help_text='[] = always; else "create", "update", "transition:<key>"')),
                ("active", models.BooleanField(default=True)),
                ("position", models.PositiveIntegerField(default=0)),
                ("page", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="rules", to="builder.page")),
            ],
            options={"ordering": ["position", "id"]},
        ),
        migrations.AddField(model_name="field", name="visible_when", field=models.TextField(blank=True)),
        migrations.AddField(model_name="field", name="required_when", field=models.TextField(blank=True)),
        migrations.AddField(model_name="field", name="readonly_when", field=models.TextField(blank=True)),
        migrations.AddField(model_name="field", name="expression", field=models.TextField(blank=True)),
        migrations.AddField(
            model_name="field", name="result_type",
            field=models.CharField(blank=True, choices=[("decimal", "decimal"), ("integer", "integer"), ("text", "text"), ("date", "date"), ("boolean", "boolean")], max_length=10),
        ),
        migrations.AlterField(
            model_name="field", name="type",
            field=models.CharField(choices=[("text", "Text"), ("textarea", "Long text"), ("email", "Email"), ("url", "Web address"), ("phone", "Phone"), ("integer", "Whole number"), ("decimal", "Decimal / money"), ("date", "Date"), ("datetime", "Date and time"), ("boolean", "Checkbox"), ("select", "Dropdown"), ("multiselect", "Multiple choice"), ("reference", "Link to another page"), ("computed", "Calculated (formula)")], max_length=20),
        ),
        migrations.AddField(
            model_name="page", name="number_pattern",
            field=models.CharField(default="{seq:5}", help_text="e.g. SO-{yyyy}-{seq:5}", max_length=60),
        ),
        migrations.AddField(
            model_name="page", name="number_reset",
            field=models.CharField(choices=[("never", "Never"), ("yearly", "Every year"), ("monthly", "Every month")], default="never", max_length=7),
        ),
        migrations.AddField(
            model_name="page", name="status_profile",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="pages", to="builder.statusprofile"),
        ),
        migrations.RunPython(create_profiles, migrations.RunPython.noop),
    ]
