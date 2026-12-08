# GET /api/dashboard/  -> everything the launchpad shows, computed here so the browser does no math
#   tiles:   one per visible page with its record count, counts per status and how many wait for me
#   totals:  records, pages, active users
#   inbox:   my_open: my records still being prepared (open or sent-back statuses I may edit, on pages with a workflow)
#            to_approve: records in a waiting status where I may run a move that needs a higher role than member
#   per_day: records created in the last 14 days, zero-filled
#   recent:  the last audit events on visible pages
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.builder.models import Page, StatusProfile
from apps.records.context import Workflow
from apps.records.models import AuditEvent, Record
from apps.records.serializers import event_data

DAYS = 14


def _waiting_statuses(workflow, user):
    """Statuses whose records wait for `user`: in progress, with a move only reviewers (manager+) may run."""
    return {
        t.source_status.key
        for t in workflow.transitions
        if t.source_status is not None and t.source_status.category == "active" and t.min_role != "member" and user.has_role(t.min_role)
    }


def _open_statuses(workflow):
    if not workflow.has_transitions:
        return set()
    return {s.key for s in workflow.statuses.values() if s.category in ("open", "cancelled") and s.owner_can_edit and not s.locks_record}


@api_view(["GET"])
def dashboard(request):
    user = request.user
    pages = Page.objects.select_related("parent")
    pages = pages if user.is_admin else pages.filter(is_published=True)
    pages = list(pages)
    page_ids = [p.pk for p in pages]
    records = Record.objects.filter(page_id__in=page_ids)
    profiles = StatusProfile.objects.filter(pk__in={p.status_profile_id for p in pages}).prefetch_related("statuses", "transitions")
    workflows = {profile.pk: Workflow(profile) for profile in profiles}

    counts = {}
    for row in records.values("page_id", "status").annotate(n=Count("id")):
        counts.setdefault(row["page_id"], {})[row["status"]] = row["n"]

    tiles, mine_q, waiting_q = [], Q(pk__in=[]), Q(pk__in=[])
    for p in pages:
        wf = workflows[p.status_profile_id]
        by_status = counts.get(p.pk, {})
        waiting = _waiting_statuses(wf, user)
        if waiting:
            waiting_q |= Q(page_id=p.pk, status__in=waiting)
        if open_statuses := _open_statuses(wf):
            mine_q |= Q(page_id=p.pk, status__in=open_statuses)
        tiles.append({
            "slug": p.slug, "title": p.title, "description": p.description, "module": p.module or "General",
            "parent": p.parent.slug if p.parent_id else None,
            "icon": p.icon, "is_published": p.is_published, "workflow_enabled": wf.has_transitions,
            "count": sum(by_status.values()), "by_status": by_status,
            "waiting": sum(n for key, n in by_status.items() if key in waiting),
        })

    inbox = {"my_open": records.filter(mine_q, created_by=user).count()}
    if user.is_manager:
        inbox["to_approve"] = records.filter(waiting_q).count()

    today = timezone.localdate()
    start = today - timedelta(days=DAYS - 1)
    created = {
        row["day"]: row["n"]
        for row in records.filter(created__date__gte=start)
        .annotate(day=TruncDate("created"))
        .values("day")
        .annotate(n=Count("id"))
    }
    per_day = [{"date": (start + timedelta(days=i)).isoformat(), "count": created.get(start + timedelta(days=i), 0)} for i in range(DAYS)]

    events = AuditEvent.objects.filter(page_id__in=page_ids).select_related("actor", "page")[:12]

    return Response({
        "tiles": tiles,
        "totals": {
            "records": records.count(),
            "pages": len(pages),
            "users": get_user_model().objects.filter(is_active=True).count(),
        },
        "inbox": inbox,
        "per_day": per_day,
        "recent": [event_data(e) for e in events],
    })
