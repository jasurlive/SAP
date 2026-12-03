"""Everything that changes records goes through here, so the rules are the same for the browser, scripts and tests.

Writes lock the page row first (select_for_update), which serialises writes per page: record numbers never
repeat and two people can't both pass a `unique` check with the same value at the same moment.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.builder import fieldtypes, numbering
from apps.builder.models import Field, Page

from .context import PageContext, fill
from .models import Attachment, AuditEvent, NumberCounter, Record

MAX_DEPTH = 5  # rollups of rollups of ...: stop here, a definition loop can't run forever


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This record changed in the meantime."
    default_code = "conflict"


def preview(page, user, raw, instance=None):
    """Run every check without saving: errors, computed values, hidden / read-only / required fields."""
    ctx = PageContext(page)
    return ctx.validate(raw, instance=instance, user=user, action="update" if instance else "create").preview()


def _title(page, data):
    value = data.get(page.title_field) if page.title_field else None
    return str(value)[:255] if not fieldtypes.is_empty(value) else ""


def _search_text(fields, data, number):
    parts = [number]
    for field in fields:
        value = data.get(field.key)
        if fieldtypes.is_empty(value) or field.type in ("boolean", "reference", "user", "file") or isinstance(value, bool):
            continue
        if field.type in ("select", "multiselect"):
            labels = {o["value"]: o["label"] for o in field.options}
            value = " ".join(labels.get(v, v) for v in (value if isinstance(value, list) else [value]))
        parts.append(str(value))
    return " ".join(parts).lower()[:20_000]


def _diff(fields, before, after):
    return {f.key: [before.get(f.key), after.get(f.key)] for f in fields if before.get(f.key) != after.get(f.key)}


def _audit(record, user, action, changes=None, note=""):
    AuditEvent.objects.create(
        page=record.page, record=record if action != AuditEvent.Action.DELETED else None,
        record_number=record.display_number, record_title=record.title,
        actor=user, action=action, changes=changes or {}, note=note,
    )


def _lock_page(page):
    return Page.objects.select_for_update().get(pk=page.pk)


def _allocate_number(page):
    """(number, number_text) for a new record; `page` is locked. Gaps are possible (a failed create
    still used its number), repeats are not."""
    number = page.next_number
    page.next_number = number + 1
    page.save(update_fields=["next_number"])
    day = timezone.localdate()
    if page.number_reset == "never":
        seq, counter = number, None
    else:
        counter, _ = NumberCounter.objects.select_for_update().get_or_create(page=page, period=numbering.period(page.number_reset, day))
        seq = counter.next_value
    text = page.format_number(seq, day)
    while Record.objects.filter(page=page, number_text=text).exists():  # the pattern changed and an old number is in the way
        seq += 1
        text = page.format_number(seq, day)
    if counter is not None:
        counter.next_value = seq + 1
        counter.save(update_fields=["next_value"])
    return number, text


def create_record(page, user, raw):
    if not user.has_role("member"):
        raise PermissionDenied("Viewers can't create records.")
    with transaction.atomic():
        page = _lock_page(page)
        ctx = PageContext(page)
        if ctx.workflow.initial is None:
            raise Conflict("This page's workflow has no statuses. An administrator has to fix it.")
        result = ctx.validate(raw, user=user, action="create")
        result.raise_errors()
        data = result.data
        number, number_text = _allocate_number(page)
        record = Record(
            page=page, number=number, number_text=number_text, data=data, title=_title(page, data),
            search_text=_search_text(ctx.fields, data, number_text),
            status=ctx.workflow.initial.key, created_by=user, updated_by=user,
        )
        record.save()
        _sync_files(ctx, record, {})
        _audit(record, user, AuditEvent.Action.CREATED)
        refresh_dependents(page.pk, {}, data)
    return record


def _check_version(record, version):
    if version is None:
        return  # scripts may skip the check; the browser always sends it
    try:
        version = int(version)
    except (TypeError, ValueError) as exc:
        raise serializers.ValidationError({"version": ["Must be a number."]}) from exc
    if version != record.version:
        updated_by = record.updated_by.display_name if record.updated_by else "someone"
        raise Conflict(f"{updated_by} changed this record after you opened it. Reload to see their changes.")


def update_record(record, user, raw, version=None):
    with transaction.atomic():
        page = _lock_page(record.page)
        record = Record.objects.select_for_update().select_related("page", "updated_by").get(pk=record.pk)
        record.page = page
        ctx = PageContext(page)
        if not ctx.workflow.can_edit(record, user):
            raise PermissionDenied("You can't edit this record in its current state.")
        _check_version(record, version)
        before = dict(record.data)
        result = ctx.validate(raw, instance=record, user=user, action="update")
        result.raise_errors()
        data = result.data
        changes = _diff(ctx.fields, before, data)
        if not changes:
            return record
        record.data = data
        record.title = _title(page, data)
        record.search_text = _search_text(ctx.fields, data, record.display_number)
        record.updated_by = user
        record.version += 1
        record.save()
        _sync_files(ctx, record, before)
        _audit(record, user, AuditEvent.Action.UPDATED, changes)
        refresh_dependents(page.pk, before, data)
    return record


def transition_record(record, user, key=None, note="", version=None, to=None):
    """Run the transition `key` (or the first allowed one leading to status `to`, for older clients)."""
    note = (note or "").strip()[:500]
    with transaction.atomic():
        record = Record.objects.select_for_update().select_related("page", "updated_by").get(pk=record.pk)
        _check_version(record, version)
        ctx = PageContext(record.page)
        allowed = ctx.allowed_transitions(record, user)
        move = next((t for t in allowed if t.key == key), None) if key else next((t for t in allowed if t.target_status.key == to), None)
        if move is None:
            if key == REPAIR and user.is_admin and ctx.workflow.status(record.status) is None and ctx.workflow.initial:
                return _set_status(record, user, ctx.workflow.initial.key, note or "Status repaired")
            what = key or to or "?"
            raise PermissionDenied(f"You can't run '{what}' on this record in its current status ({ctx.workflow.label(record.status).lower()}).")
        if move.require_note and not note:
            raise serializers.ValidationError({"note": [f"Add a note to {move.label.lower()}."]})
        target = move.target_status.key
        if move.validate or move.required_fields:
            result = ctx.validate({}, instance=record, user=user, action=f"transition:{move.key}", status=target)
            for field_key in move.required_fields:
                field = ctx.by_key.get(field_key)
                if field and field_key not in result.hidden and fieldtypes.is_empty(result.data.get(field_key)):
                    result.error(field_key, f"Fill this in to {move.label.lower()}.")
            if move.validate or result.errors:
                result.raise_errors()
        return _set_status(record, user, target, note)


REPAIR = "_repair"  # admins move a record out of a status its workflow no longer has


def _set_status(record, user, target, note):
    old = record.status
    record.status = target
    record.updated_by = user
    record.version += 1
    record.save(update_fields=["status", "updated_by", "version", "updated"])
    _audit(record, user, AuditEvent.Action.STATUS, {"status": [old, target]}, note)
    refresh_dependents(record.page_id, record.data, record.data)  # rollup filters may read the status
    return record


def transitions_data(ctx, record, user):
    moves = [
        {
            "key": t.key, "label": t.label, "to": t.target_status.key, "to_label": t.target_status.label,
            "style": t.style, "require_note": t.require_note, "confirm": fill(t.confirm_text, record) if t.confirm_text else "",
        }
        for t in ctx.allowed_transitions(record, user)
    ]
    if user.is_admin and ctx.workflow.status(record.status) is None and ctx.workflow.initial:
        moves.append({"key": REPAIR, "label": "Repair status", "to": ctx.workflow.initial.key, "to_label": ctx.workflow.initial.label,
                      "style": "default", "require_note": False, "confirm": ""})
    return moves


def referencing_records(record):
    """Records on other pages (or this one) whose link fields point at `record`."""
    found = []
    for field in Field.objects.filter(reference_page_id=record.page_id, type="reference").select_related("page"):
        for other in Record.objects.filter(page=field.page, **{f"data__{field.key}": record.pk}).select_related("page")[:5]:
            found.append(f"{other.page.title} {other.display_number}")
    return found


def delete_record(record, user):
    if not PageContext(record.page).workflow.can_delete(record, user):
        raise PermissionDenied("You can't delete this record in its current state.")
    with transaction.atomic():
        record = Record.objects.select_for_update().select_related("page").get(pk=record.pk)
        users = referencing_records(record)
        if users:
            raise Conflict(f"Other records link to this one: {', '.join(users)}. Change them first.")
        _audit(record, user, AuditEvent.Action.DELETED)
        files = [a.file for a in record.attachments.all()]
        page_id, data = record.page_id, dict(record.data)
        record.delete()
        refresh_dependents(page_id, data, {})
        transaction.on_commit(lambda: [f.delete(save=False) for f in files])


# ---------------------------------------------------------------- files


def _sync_files(ctx, record, before):
    """Attach newly listed uploads to the record; delete the ones its file fields no longer list."""
    for field in ctx.fields:
        if field.type != "file":
            continue
        now = set(record.data.get(field.key) or [])
        was = set(before.get(field.key) or [])
        if now:
            Attachment.objects.filter(pk__in=now, page=record.page, field_key=field.key, record__isnull=True).update(record=record)
        if gone := was - now:
            for attachment in Attachment.objects.filter(pk__in=gone, record=record):
                stored = attachment.file
                attachment.delete()
                transaction.on_commit(lambda f=stored: f.delete(save=False))


# ---------------------------------------------------------------- rollups and formulas kept up to date


def refresh_dependents(page_id, before, after, depth=0):
    """A record of page `page_id` changed from `before` to `after` (dicts of data; {} = didn't exist).
    Recalculate the rollups of the records it links to (old and new link), then their formulas, and go on
    to whatever rolls those up. Runs in the caller's transaction. Derived values don't bump `version`:
    people never send them, so nobody's edit is lost."""
    if depth >= MAX_DEPTH:
        return
    rollups = Field.objects.filter(type="rollup", reference_page_id=page_id).select_related("page")
    targets = {}
    for field in rollups:
        link = (field.rollup or {}).get("link")
        ids = {v for v in (before.get(link), after.get(link)) if isinstance(v, int) and not isinstance(v, bool)}
        if ids:
            targets.setdefault(field.page_id, (field.page, set()))[1].update(ids)
    for target_page, ids in targets.values():
        ctx = PageContext(target_page)
        for target in Record.objects.select_for_update().filter(page=target_page, pk__in=ids):
            _rederive(ctx, target, depth)


def _rederive(ctx, record, depth=0):
    old = dict(record.data)
    data = ctx.derive(dict(record.data), record)
    if data == old:
        return False
    record.data = data
    record.title = _title(ctx.page, data)
    record.search_text = _search_text(ctx.fields, data, record.number_text)
    record.save(update_fields=["data", "title", "search_text", "updated"])
    refresh_dependents(ctx.page.pk, old, data, depth + 1)
    return True


def recalculate_page(page):
    """After a formula or rollup definition changed: recalculate every record of the page. Returns how many
    changed. One transaction per 500 records so a big page doesn't hold the lock for long."""
    changed = 0
    ids = list(Record.objects.filter(page=page).values_list("pk", flat=True))
    for start in range(0, len(ids), 500):
        with transaction.atomic():
            ctx = PageContext(_lock_page(page))
            for record in Record.objects.select_for_update().filter(pk__in=ids[start:start + 500]):
                changed += _rederive(ctx, record)
    return changed
