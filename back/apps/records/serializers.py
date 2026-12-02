# records are shaped by hand instead of a ModelSerializer: their columns come from the page's fields,
# and links to other pages are resolved for a whole list in one query per link field
from collections import defaultdict

from .models import AuditEvent, Record


def _person(user):
    return {"id": user.pk, "name": user.display_name} if user else None


def resolve_references(page, records):
    """{field_key: {record_id: {"id", "number", "title"}}} for every link field of the page."""
    fields = [f for f in page.fields.all() if f.type == "reference" and f.reference_page_id]
    wanted = defaultdict(set)
    for record in records:
        for field in fields:
            value = record.data.get(field.key)
            if isinstance(value, int):
                wanted[field.reference_page_id].add(value)
    found = {}
    for page_id, ids in wanted.items():
        for target in Record.objects.filter(page_id=page_id, pk__in=ids).select_related("page").only("id", "number", "title", "page__number_prefix"):
            found[(page_id, target.pk)] = {"id": target.pk, "number": target.display_number, "title": target.title}
    return {
        field.key: {
            rid: found.get((field.reference_page_id, rid), {"id": rid, "number": "?", "title": "(deleted)"})
            for rid in {r.data.get(field.key) for r in records if isinstance(r.data.get(field.key), int)}
        }
        for field in fields
    }


def record_data(record, user, refs=None):
    refs = refs or {}
    return {
        "id": record.pk,
        "number": record.display_number,
        "title": record.title,
        "status": record.status,
        "status_label": record.get_status_display(),
        "data": record.data,
        "refs": {key: by_id[record.data[key]] for key, by_id in refs.items() if isinstance(record.data.get(key), int)},
        "version": record.version,
        "created": record.created,
        "updated": record.updated,
        "created_by": _person(record.created_by),
        "updated_by": _person(record.updated_by),
        "permissions": {
            "can_edit": record.can_edit(user),
            "can_delete": record.can_delete(user),
            "transitions": record.allowed_transitions(user),
        },
    }


def records_data(page, records, user):
    records = list(records)
    refs = resolve_references(page, records)
    return [record_data(r, user, refs) for r in records]


def event_data(event, page=None):
    page = page or event.page
    return {
        "id": event.pk,
        "action": event.action,
        "action_label": event.get_action_display(),
        "record_id": event.record_id,
        "record_number": event.record_number,
        "record_title": event.record_title,
        "page": {"slug": page.slug, "title": page.title},
        "actor": _person(event.actor),
        "changes": event.changes,
        "note": event.note,
        "created": event.created,
    }


ACTIONS = [{"value": v, "label": str(label)} for v, label in AuditEvent.Action.choices]
STATUSES = [{"value": v, "label": str(label)} for v, label in Record.Status.choices]
