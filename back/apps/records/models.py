import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models

from apps.builder.models import Page
from apps.core.models import TimeStampedModel


class Record(TimeStampedModel):
    """One row of a page. Its values live in `data`, keyed by the page's field keys, already validated."""

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="records")
    number = models.PositiveIntegerField()  # per page, always increasing: ordering and the unique row id
    number_text = models.CharField(max_length=40)  # formatted with the page's pattern when created; never renamed
    data = models.JSONField(default=dict)
    # copy of the page's parent link value (builder Field.is_parent_link), as a real column: indexed and joined
    # for child tables, breadcrumbs and cascading deletes. services keeps it in step with `data`.
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    title = models.CharField(max_length=255, blank=True)  # copy of the title field, for lists and links
    search_text = models.TextField(blank=True)  # lowercased values, for ?search=
    status = models.CharField(max_length=50)  # a Status.key of the page's status profile (see apps.records.workflow)
    version = models.PositiveIntegerField(default=1)  # optimistic locking: edits must send the version they read
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["page", "number"], name="unique_record_number_per_page"),
            models.UniqueConstraint(fields=["page", "number_text"], name="unique_record_number_text_per_page"),
        ]
        indexes = [models.Index(fields=["page", "status"]), models.Index(fields=["page", "-created"]), models.Index(fields=["parent", "page"])]

    def __str__(self):
        return f"{self.display_number} {self.title}".strip()

    @property
    def display_number(self):
        return self.number_text

    def is_owner(self, user):
        return self.created_by_id == user.pk


class NumberCounter(models.Model):
    """The next counter value of a page's number pattern for one period ("" = never resets, "2026", "2026-12")."""

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="number_counters")
    period = models.CharField(max_length=7, blank=True)
    next_value = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["page", "period"], name="unique_counter_per_page_period")]


class AuditEvent(models.Model):
    """Who did what to which record, kept when the record is deleted."""

    class Action(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        STATUS = "status", "Status changed"
        DELETED = "deleted", "Deleted"

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="audit_events")
    record = models.ForeignKey(Record, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    record_number = models.CharField(max_length=30)
    record_title = models.CharField(max_length=255, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)
    changes = models.JSONField(default=dict, blank=True)  # {"field": [old, new]} or {"status": [old, new]}
    note = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [models.Index(fields=["page", "-created"])]


def _files_storage():
    return FileSystemStorage(location=settings.FILES_ROOT, base_url=None)


class Attachment(models.Model):
    """An uploaded file. It belongs to a page and a file field; `record` is set when the record that lists it
    is saved (uploads happen before the record exists). Downloads go through an authenticated view."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="attachments")
    record = models.ForeignKey(Record, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    field_key = models.CharField(max_length=50)
    file = models.FileField(storage=_files_storage, upload_to="%Y/%m/")
    name = models.CharField(max_length=200)
    size = models.PositiveBigIntegerField()
    content_type = models.CharField(max_length=100)
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]

    def __str__(self):
        return self.name

    def info(self):
        return {"id": str(self.pk), "name": self.name, "size": self.size, "content_type": self.content_type}
