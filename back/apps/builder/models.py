import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

from django.utils import timezone

from apps.core.models import TimeStampedModel

from . import fieldtypes, numbering

slug_validator = RegexValidator(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "Use lowercase letters, digits and single dashes.")
key_validator = RegexValidator(fieldtypes.KEY_RE.pattern, "Start with a letter; use lowercase letters, digits and _.")

# short names of the original icon set (front/src/lib/icons.tsx); any react-icons icon ("lu:LuTrainFront")
# or an uploaded SVG ("asset:<uuid>") works as well
ICONS = [
    "grid", "box", "users", "user", "cart", "truck", "file", "clipboard", "briefcase", "dollar",
    "calendar", "tool", "package", "database", "layers", "home", "flag", "tag", "map", "phone",
]
ICON_PACKS = ["lu", "fi", "md", "tb", "pi", "fa6", "ri", "bs", "gi", "hi2", "io5", "bi", "ci", "si"]
ICON_RE = re.compile(r"^(?:[a-z]+|(?:%s):[A-Z][A-Za-z0-9]{1,60}|asset:[0-9a-f-]{36})$" % "|".join(ICON_PACKS))


def validate_icon(value):
    if not ICON_RE.match(value or "") or (":" not in value and value not in ICONS):
        raise ValidationError("Pick an icon from the list, a library icon like lu:LuWrench, or an uploaded one.")
    if value.startswith("asset:") and not IconAsset.objects.filter(pk=value[6:]).exists():
        raise ValidationError("That uploaded icon doesn't exist any more.")


class IconAsset(TimeStampedModel):
    """An uploaded SVG icon, stored cleaned (builder/svg.py). `colored` icons keep their own colours;
    the others are drawn in the text colour, so they follow light and dark themes."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60)
    svg = models.TextField()
    colored = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


COLOR_RE = r"^#[0-9a-fA-F]{6}$"
color_validator = RegexValidator(COLOR_RE, "Use a colour like #3f9a63.")


class StatusProfile(TimeStampedModel):
    """A reusable set of statuses and the moves between them. Several pages may share one.
    The platform ships two (`is_system`): "simple" (one status, no moves) and "approval"."""

    key = models.CharField(max_length=50, unique=True, validators=[key_validator])
    label = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    is_system = models.BooleanField(default=False, help_text="Shipped with the platform: editable, not deletable")

    class Meta:
        ordering = ["-is_system", "label"]

    def __str__(self):
        return self.label


class Status(models.Model):
    class Category(models.TextChoices):  # fixed in code: the inbox and reports rely on them
        OPEN = "open", "Open (being prepared)"
        ACTIVE = "active", "In progress / waiting"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    profile = models.ForeignKey(StatusProfile, on_delete=models.CASCADE, related_name="statuses")
    key = models.CharField(max_length=50, validators=[key_validator], help_text="Stored on records; fixed once records use it")
    label = models.CharField(max_length=80)
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.OPEN)
    color = models.CharField(max_length=7, default="#888888", validators=[color_validator])
    is_initial = models.BooleanField(default=False, help_text="New records start here; exactly one per profile")
    owner_can_edit = models.BooleanField(default=True, help_text="The record's creator may still edit it")
    locks_record = models.BooleanField(default=False, help_text="Nobody edits; only transitions move it on")
    allow_delete = models.BooleanField(default=True, help_text="Owners and managers may delete; otherwise only admins")
    editable_fields = models.JSONField(default=list, blank=True, help_text="[] = every field; else only these keys")
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["profile", "key"], name="unique_status_key_per_profile")]

    def __str__(self):
        return f"{self.profile.key}.{self.key}"


class Transition(models.Model):
    class Style(models.TextChoices):
        DEFAULT = "default", "Normal"
        PRIMARY = "primary", "Primary"
        DANGER = "danger", "Danger"

    profile = models.ForeignKey(StatusProfile, on_delete=models.CASCADE, related_name="transitions")
    key = models.CharField(max_length=50, validators=[key_validator])
    label = models.CharField(max_length=80)
    source = models.ForeignKey(Status, null=True, blank=True, on_delete=models.CASCADE, related_name="+", help_text="Empty = from any status")
    target = models.ForeignKey(Status, on_delete=models.CASCADE, related_name="+")
    min_role = models.CharField(max_length=10, default="member", help_text="member | manager | admin")
    owner_only = models.BooleanField(default=False, help_text="Members may run it on their own records only (managers always may)")
    condition = models.TextField(blank=True, help_text="Expression; the move is offered only when it is true")
    require_note = models.BooleanField(default=False)
    required_fields = models.JSONField(default=list, blank=True)
    validate = models.BooleanField(default=False, help_text="Check every field and rule again before moving")
    confirm_text = models.CharField(max_length=200, blank=True)
    style = models.CharField(max_length=10, choices=Style.choices, default=Style.DEFAULT)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["profile", "key"], name="unique_transition_key_per_profile")]

    def __str__(self):
        return f"{self.profile.key}.{self.key}"


def default_profile_id():
    profile = StatusProfile.objects.filter(key="simple").only("pk").first()
    return profile.pk if profile else None


class Page(TimeStampedModel):
    """A screen people fill in: its fields are defined in the builder, its rows are records.Record.
    Pages form a tree (`parent`), as deep as needed; a sub-page has its parent's module."""

    MAX_DEPTH = 100  # a guard for walking the tree, not a design limit

    slug = models.SlugField(max_length=50, unique=True, validators=[slug_validator])
    title = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    module = models.CharField(max_length=40, blank=True, help_text="Group in the launchpad, e.g. Sales")
    icon = models.CharField(max_length=80, default="grid", validators=[validate_icon])
    number_pattern = models.CharField(max_length=60, default="{seq:5}", help_text="e.g. SO-{yyyy}-{seq:5}")
    number_reset = models.CharField(max_length=7, default="never", choices=[("never", "Never"), ("yearly", "Every year"), ("monthly", "Every month")])
    next_number = models.PositiveIntegerField(default=1, editable=False)
    title_field = models.CharField(max_length=50, blank=True, help_text="Key of the field that names a record")
    status_profile = models.ForeignKey(StatusProfile, on_delete=models.PROTECT, related_name="pages", default=default_profile_id)
    is_published = models.BooleanField(default=False, help_text="Only admins see unpublished pages")
    position = models.PositiveIntegerField(default=0)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children",
                               help_text="Shown inside this page in the menu; empty = top level")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        # menu order, set in the builder: a module sits where its first page is (POST /api/pages/reorder/)
        ordering = ["position", "id"]

    def __str__(self):
        return self.title

    def format_number(self, seq, day=None):
        return numbering.format_number(self.number_pattern, seq, day or timezone.localdate(), self.slug)

    @property
    def workflow_enabled(self):
        return self.status_profile.transitions.exists()

    def ancestors(self):
        """Parent first, root last."""
        out, page, seen = [], self.parent, {self.pk}
        while page is not None and page.pk not in seen and len(out) < self.MAX_DEPTH:
            out.append(page)
            seen.add(page.pk)
            page = page.parent
        return out

    def descendant_ids(self):
        """Every page below this one, at any depth."""
        found, level = set(), {self.pk}
        while level:
            level = set(Page.objects.filter(parent_id__in=level).values_list("pk", flat=True)) - found - {self.pk}
            found |= level
        return found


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
    # conditions (expressions, apps/core/expr.py); empty = always visible / never required by condition / editable
    visible_when = models.TextField(blank=True)
    required_when = models.TextField(blank=True)
    readonly_when = models.TextField(blank=True)
    # computed fields: the value is calculated from `expression` on every save and stored like any other value
    expression = models.TextField(blank=True)
    result_type = models.CharField(max_length=10, blank=True, choices=[(t, t) for t in fieldtypes.RESULT_TYPES])
    # rollup fields: {"link": key of the link field on reference_page pointing here, "agg": count|sum|min|max|avg,
    #                 "field": key summed on reference_page, "filter": expression over those records}
    rollup = models.JSONField(null=True, blank=True)
    # a link field marked as the parent link: each record belongs to the linked record (order lines to their
    # order). The parent shows them as a table, deleting it deletes them. At most one per page; it may point
    # at its own page, which nests records as deep as needed (tasks and sub-tasks).
    is_parent_link = models.BooleanField(default=False)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["page", "key"], name="unique_field_key_per_page")]

    def __str__(self):
        return f"{self.page.slug}.{self.key}"


class Rule(TimeStampedModel):
    """A cross-field check: `condition` must be true for the record to be saved."""

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="rules")
    condition = models.TextField(help_text="Must be TRUE for the record to be valid, e.g. delivery_date >= order_date")
    message = models.CharField(max_length=200)
    field_key = models.CharField(max_length=50, blank=True, help_text="Show the error next to this field; empty = top of the form")
    applies_on = models.JSONField(default=list, blank=True, help_text='[] = always; else "create", "update", "transition:<key>"')
    active = models.BooleanField(default=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.page.slug}: {self.message}"
