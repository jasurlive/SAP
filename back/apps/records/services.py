"""Everything that changes records goes through here, so the rules are the same for the browser, scripts and tests.

Writes lock the page row first (select_for_update), which serialises writes per page: record numbers never
repeat and two people can't both pass a `unique` check with the same value at the same moment.
"""

from django.db import transaction
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.builder import fieldtypes
from apps.builder.models import Field, Page

from .models import AuditEvent, Record


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This record changed in the meantime."
    default_code = "conflict"


def _fields(page):
    return list(page.fields.select_related("reference_page").order_by("position", "id"))


def validate_data(page, fields, raw, instance=None):
    """Clean `raw` ({key: value}) against the page's fields. On create, missing keys get the field default;
    on update, missing keys keep their stored value (PATCH semantics). Returns the full data dict.
    Raises ValidationError({"data": {key: [message]}})."""
    if not isinstance(raw, dict):
        raise serializers.ValidationError({"data": {"_": ["Send the values as an object: {\"field_key\": value}."]}})

    by_key = {f.key: f for f in fields}
    errors = {key: ["This page has no such field."] for key in raw if key not in by_key}
    data = dict(instance.data) if instance else {}  # keeps values of deleted fields, hidden but not lost

    for field in fields:
        if field.key in raw:
            value = raw[field.key]
        elif instance is not None:
            value = instance.data.get(field.key)
        else:
            value = field.default
        try:
            value = fieldtypes.clean_value(field.type, value, field.options)
            if fieldtypes.is_empty(value) and field.required:  # a checkbox is never empty: use must_be_true
                raise fieldtypes.FieldError("This field is required.")
            if not fieldtypes.is_empty(value):
                fieldtypes.run_validators(field.type, value, field.validators)
                if field.type == "reference":
                    if not Record.objects.filter(page_id=field.reference_page_id, pk=value).exists():
                        raise fieldtypes.FieldError("The linked record doesn't exist.")
                if field.validators.get("unique"):
                    lookup = f"data__{field.key}__iexact" if isinstance(value, str) else f"data__{field.key}"
                    clash = Record.objects.filter(page=page, **{lookup: value})
                    if instance is not None:
                        clash = clash.exclude(pk=instance.pk)
                    if clash.exists():
                        raise fieldtypes.FieldError(f"Another record already uses this value ({clash.first().display_number}).")
        except fieldtypes.FieldError as exc:
            errors[field.key] = [str(exc)]
            continue
        data[field.key] = value

    if errors:
        raise serializers.ValidationError({"data": errors})
    return data


def _title(page, data):
    value = data.get(page.title_field) if page.title_field else None
    return str(value)[:255] if not fieldtypes.is_empty(value) else ""


def _search_text(fields, data, number):
    parts = [number]
    for field in fields:
        value = data.get(field.key)
        if fieldtypes.is_empty(value) or field.type in ("boolean", "reference"):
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


def create_record(page, user, raw):
    if not user.has_role("member"):
        raise PermissionDenied("Viewers can't create records.")
    with transaction.atomic():
        page = _lock_page(page)
        fields = _fields(page)
        data = validate_data(page, fields, raw)
        number = page.next_number
        page.next_number = number + 1
        page.save(update_fields=["next_number"])
        record = Record(
            page=page, number=number, data=data, title=_title(page, data),
            search_text=_search_text(fields, data, page.format_number(number)),
            status=Record.Status.DRAFT if page.workflow_enabled else Record.Status.ACTIVE,
            created_by=user, updated_by=user,
        )
        record.save()
        _audit(record, user, AuditEvent.Action.CREATED)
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
        if not record.can_edit(user):
            raise PermissionDenied("You can't edit this record in its current state.")
        _check_version(record, version)
        fields = _fields(page)
        before = dict(record.data)
        data = validate_data(page, fields, raw, instance=record)
        changes = _diff(fields, before, data)
        if not changes:
            return record
        record.data = data
        record.title = _title(page, data)
        record.search_text = _search_text(fields, data, record.display_number)
        record.updated_by = user
        record.version += 1
        record.save()
        _audit(record, user, AuditEvent.Action.UPDATED, changes)
    return record


def transition_record(record, user, target, note="", version=None):
    note = (note or "").strip()[:500]
    with transaction.atomic():
        record = Record.objects.select_for_update().select_related("page", "updated_by").get(pk=record.pk)
        _check_version(record, version)
        if target not in {m["to"] for m in record.allowed_transitions(user)}:
            raise PermissionDenied(f"You can't move this record from {record.get_status_display().lower()} to {target}.")
        if target == Record.Status.REJECTED and not note:
            raise serializers.ValidationError({"note": ["Say why it is rejected."]})
        if target == Record.Status.SUBMITTED:
            validate_data(record.page, _fields(record.page), {}, instance=record)  # rules may have changed since it was saved
        old = record.status
        record.status = target
        record.updated_by = user
        record.version += 1
        record.save(update_fields=["status", "updated_by", "version", "updated"])
        _audit(record, user, AuditEvent.Action.STATUS, {"status": [old, target]}, note)
    return record


def referencing_records(record):
    """Records on other pages (or this one) whose link fields point at `record`."""
    found = []
    for field in Field.objects.filter(reference_page_id=record.page_id).select_related("page"):
        for other in Record.objects.filter(page=field.page, **{f"data__{field.key}": record.pk}).select_related("page")[:5]:
            found.append(f"{other.page.title} {other.display_number}")
    return found


def delete_record(record, user):
    if not record.can_delete(user):
        raise PermissionDenied("You can't delete this record in its current state.")
    with transaction.atomic():
        record = Record.objects.select_for_update().select_related("page").get(pk=record.pk)
        users = referencing_records(record)
        if users:
            raise Conflict(f"Other records link to this one: {', '.join(users)}. Change them first.")
        _audit(record, user, AuditEvent.Action.DELETED)
        record.delete()
