from django.conf import settings
from django.db import models

from apps.builder.models import Page
from apps.core.models import TimeStampedModel


class Record(TimeStampedModel):
    """One row of a page. Its values live in `data`, keyed by the page's field keys, already validated."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"  # pages without workflow
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    # status -> {next status: minimum role}. "member" moves also need the member to own the record.
    TRANSITIONS = {
        Status.DRAFT: {Status.SUBMITTED: "member"},
        Status.SUBMITTED: {Status.APPROVED: "manager", Status.REJECTED: "manager", Status.DRAFT: "member"},
        Status.REJECTED: {Status.DRAFT: "member"},
        Status.APPROVED: {Status.DRAFT: "admin"},  # reopen
    }
    TRANSITION_LABELS = {
        (Status.DRAFT, Status.SUBMITTED): "Submit",
        (Status.SUBMITTED, Status.APPROVED): "Approve",
        (Status.SUBMITTED, Status.REJECTED): "Reject",
        (Status.SUBMITTED, Status.DRAFT): "Withdraw",
        (Status.REJECTED, Status.DRAFT): "Reopen",
        (Status.APPROVED, Status.DRAFT): "Reopen",
    }
    OPEN = {Status.ACTIVE, Status.DRAFT, Status.REJECTED}  # owners may still edit

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="records")
    number = models.PositiveIntegerField()
    data = models.JSONField(default=dict)
    title = models.CharField(max_length=255, blank=True)  # copy of the title field, for lists and links
    search_text = models.TextField(blank=True)  # lowercased values, for ?search=
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    version = models.PositiveIntegerField(default=1)  # optimistic locking: edits must send the version they read
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["page", "number"], name="unique_record_number_per_page")]
        indexes = [models.Index(fields=["page", "status"]), models.Index(fields=["page", "-created"])]

    def __str__(self):
        return f"{self.display_number} {self.title}".strip()

    @property
    def display_number(self):
        return self.page.format_number(self.number)

    # ---- rules: who may do what, decided here and sent to the browser with every record

    def is_owner(self, user):
        return self.created_by_id == user.pk

    def can_edit(self, user):
        if not user.has_role("member") or self.status == self.Status.APPROVED:
            return False
        if user.is_manager:
            return True
        return self.is_owner(user) and self.status in self.OPEN

    def can_delete(self, user):
        if user.is_admin:
            return True
        if self.status == self.Status.APPROVED or not user.has_role("member"):
            return False
        return user.is_manager or (self.is_owner(user) and self.status in (self.Status.ACTIVE, self.Status.DRAFT))

    def allowed_transitions(self, user):
        if not self.page.workflow_enabled:
            return []
        moves = []
        for target, role in self.TRANSITIONS.get(self.status, {}).items():
            if not user.has_role(role):
                continue
            if role == "member" and not (user.is_manager or self.is_owner(user)):
                continue
            moves.append({"to": target, "label": self.TRANSITION_LABELS[(self.status, target)]})
        return moves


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
