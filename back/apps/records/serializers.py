# records are shaped by hand instead of a ModelSerializer: their columns come from the page's fields,
# and links to other pages are resolved for a whole list in one query per link field
from collections import defaultdict

from .models import AuditEvent, Record
from .services import transitions_data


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
        for target in Record.objects.filter(page_id=page_id, pk__in=ids).only("id", "number_text", "title"):
            found[(page_id, target.pk)] = {"id": target.pk, "number": target.display_number, "title": target.title}
    return {
        field.key: {
            rid: found.get((field.reference_page_id, rid), {"id": rid, "number": "?", "title": "(deleted)"})
            for rid in {r.data.get(field.key) for r in records if isinstance(r.data.get(field.key), int)}
        }
        for field in fields
    }


def resolve_people(page, records):
    """{user_id: {"id", "name", "active"}} for the person fields of these records."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    keys = [f.key for f in page.fields.all() if f.type == "user"]
    ids = {r.data.get(k) for r in records for k in keys if isinstance(r.data.get(k), int)}
    if not ids:
        return {}
    return {u.pk: {"id": u.pk, "name": u.display_name, "active": u.is_active} for u in get_user_model().objects.filter(pk__in=ids)}


def resolve_files(page, records):
    """{record_id: [file info]} for the file fields of these records (names for lists, sizes for the form)."""
    from .models import Attachment  # noqa: PLC0415

    if not any(f.type == "file" for f in page.fields.all()):
        return {}
    found = {}
    for a in Attachment.objects.filter(record__in=[r.pk for r in records]):
        found.setdefault(a.record_id, []).append(a.info())
    return found


def _extras(page, records):
    return resolve_people(page, records), resolve_files(page, records)


def record_data(record, user, ctx, refs=None):
    """One record as the API sends it, with what `user` may do with it (decided here, not in the browser)."""
    refs = refs or {}
    wf = ctx.workflow
    can_edit = wf.can_edit(record, user)
    return {
        "id": record.pk,
        "number": record.display_number,
        "title": record.title,
        "status": record.status,
        "status_label": wf.label(record.status),
        "status_color": wf.color(record.status),
        "data": record.data,
        "refs": {key: by_id[record.data[key]] for key, by_id in refs.items() if isinstance(record.data.get(key), int)},
        "people": resolve_people(ctx.page, [record]),
        "files": resolve_files(ctx.page, [record]).get(record.pk, []),
        "version": record.version,
        "created": record.created,
        "updated": record.updated,
        "created_by": _person(record.created_by),
        "updated_by": _person(record.updated_by),
        "permissions": {
            "can_edit": can_edit,
            "can_delete": wf.can_delete(record, user),
            "transitions": transitions_data(ctx, record, user),
            "editable_fields": sorted(wf.editable_keys(record.status) or []) if can_edit else [],
        },
    }


def records_data(ctx, records, user):
    """A list of records; transitions are left out (they need a check per record), the detail has them."""
    records = list(records)
    refs = resolve_references(ctx.page, records)
    people, files = _extras(ctx.page, records)
    wf = ctx.workflow
    return [
        {
            "id": r.pk,
            "number": r.display_number,
            "title": r.title,
            "status": r.status,
            "status_label": wf.label(r.status),
            "status_color": wf.color(r.status),
            "data": r.data,
            "refs": {key: by_id[r.data[key]] for key, by_id in refs.items() if isinstance(r.data.get(key), int)},
            "people": people,
            "files": files.get(r.pk, []),
            "version": r.version,
            "created": r.created,
            "updated": r.updated,
            "created_by": _person(r.created_by),
            "updated_by": _person(r.updated_by),
        }
        for r in records
    ]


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
