from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from apps.core.models import TimeStampedModel

from . import fieldtypes

slug_validator = RegexValidator(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "Use lowercase letters, digits and single dashes.")
key_validator = RegexValidator(fieldtypes.KEY_RE.pattern, "Start with a letter; use lowercase letters, digits and _.")

# icon names the frontend knows (front/src/lib/icons.tsx); keep both lists in sync
ICONS = [
    "grid", "box", "users", "user", "cart", "truck", "file", "clipboard", "briefcase", "dollar",
    "calendar", "tool", "package", "database", "layers", "home", "flag", "tag", "map", "phone",
]


class Page(TimeStampedModel):
    """A screen people fill in: its fields are defined in the builder, its rows are records.Record."""

    slug = models.SlugField(max_length=50, unique=True, validators=[slug_validator])
    title = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    module = models.CharField(max_length=40, blank=True, help_text="Group in the launchpad, e.g. Sales")
    icon = models.CharField(max_length=20, default="grid", choices=[(i, i) for i in ICONS])
    number_prefix = models.CharField(max_length=10, blank=True, help_text="Records are numbered like SO-00042")
    next_number = models.PositiveIntegerField(default=1, editable=False)
    title_field = models.CharField(max_length=50, blank=True, help_text="Key of the field that names a record")
    workflow_enabled = models.BooleanField(default=False, help_text="draft -> submitted -> approved / rejected")
    is_published = models.BooleanField(default=False, help_text="Only admins see unpublished pages")
    position = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["module", "position", "title"]

    def __str__(self):
        return self.title

    def format_number(self, number):
        return f"{self.number_prefix}{number:05d}"


class Field(TimeStampedModel):
    class Width(models.TextChoices):
        FULL = "full", "Full width"
        HALF = "half", "Half"
        THIRD = "third", "Third"

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="fields")
    key = models.CharField(max_length=50, validators=[key_validator], help_text="Name in the data and the API; fixed once records exist")
    label = models.CharField(max_length=80)
    type = models.CharField(max_length=20, choices=[(k, v["label"]) for k, v in fieldtypes.TYPES.items()])
    required = models.BooleanField(default=False)
    help_text = models.CharField(max_length=200, blank=True)
    placeholder = models.CharField(max_length=100, blank=True)
    default = models.JSONField(null=True, blank=True)
    options = models.JSONField(default=list, blank=True)  # [{"value": "eu", "label": "Europe"}] for select / multiselect
    validators = models.JSONField(default=dict, blank=True)  # {"min_length": 3, "pattern": "^[A-Z]+$", "unique": true}
    reference_page = models.ForeignKey(Page, null=True, blank=True, on_delete=models.PROTECT, related_name="referenced_by")
    width = models.CharField(max_length=10, choices=Width.choices, default=Width.FULL)
    show_in_list = models.BooleanField(default=True)
    section = models.CharField(max_length=60, blank=True, help_text="Fields with the same section are grouped under a heading")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["page", "key"], name="unique_field_key_per_page")]

    def __str__(self):
        return f"{self.page.slug}.{self.key}"
