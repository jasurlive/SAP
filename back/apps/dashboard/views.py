# GET /api/dashboard/  -> everything the launchpad shows, computed here so the browser does no math
#   tiles:   one per visible page with its record count and counts per status
#   totals:  records, pages, active users
#   inbox:   my open drafts/rejected records; for managers also everything waiting for approval
#   per_day: records created in the last 14 days, zero-filled
#   recent:  the last audit events on visible pages
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.builder.models import Page
from apps.records.models import AuditEvent, Record
from apps.records.serializers import event_data

DAYS = 14


@api_view(["GET"])
def dashboard(request):
    user = request.user
    pages = Page.objects.all() if user.is_admin else Page.objects.filter(is_published=True)
    pages = list(pages)
    page_ids = [p.pk for p in pages]
    records = Record.objects.filter(page_id__in=page_ids)

    counts = {}
    for row in records.values("page_id", "status").annotate(n=Count("id")):
        counts.setdefault(row["page_id"], {})[row["status"]] = row["n"]

    tiles = [
        {
            "slug": p.slug, "title": p.title, "description": p.description, "module": p.module or "General",
            "icon": p.icon, "is_published": p.is_published, "workflow_enabled": p.workflow_enabled,
            "count": sum(counts.get(p.pk, {}).values()), "by_status": counts.get(p.pk, {}),
        }
        for p in pages
    ]

    mine_open = records.filter(created_by=user, status__in=[Record.Status.DRAFT, Record.Status.REJECTED])
    inbox = {"my_open": mine_open.count()}
    if user.is_manager:
        inbox["to_approve"] = records.filter(status=Record.Status.SUBMITTED).count()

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
