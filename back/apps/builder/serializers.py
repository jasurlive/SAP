import re

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import serializers

from apps.core import expr

from . import fieldtypes, numbering
from .models import COLOR_RE, Field, Page, Rule, Status, StatusProfile, Transition
from .usage import field_users, profile_field_problems

ROLES = ["member", "manager", "admin"]
CONDITIONS = ("visible_when", "required_when", "readonly_when")


def _names(page, fields=None):
    from apps.records.context import names_for  # noqa: PLC0415 (records imports builder models)

    return names_for(page, fields)


def _check_expression(source, names, field_name):
    message = expr.check(source, names)
    if message:
        raise serializers.ValidationError({field_name: [message]})
    return source.strip()


# ---------------------------------------------------------------- fields


class FieldSerializer(serializers.ModelSerializer):
    reference_page = serializers.SlugRelatedField(slug_field="slug", queryset=Page.objects.all(), required=False, allow_null=True)
    reference_page_title = serializers.CharField(source="reference_page.title", read_only=True, default=None)

    class Meta:
        model = Field
        fields = [
            "id", "key", "label", "type", "required", "help_text", "placeholder", "default", "options", "validators",
            "reference_page", "reference_page_title", "width", "show_in_list", "section", "position",
            "visible_when", "required_when", "readonly_when", "expression", "result_type", "rollup", "is_parent_link",
        ]
        read_only_fields = ["position"]

    def validate(self, data):
        page = self.context["page"] if self.instance is None else self.instance.page
        get = lambda name, fallback=None: data.get(name, getattr(self.instance, name, fallback) if self.instance else fallback)  # noqa: E731

        key = get("key")
        field_type = get("type")
        has_records = page.records.exists()
        computed = bool(fieldtypes.TYPES.get(field_type, {}).get("computed"))

        # the key names the data in every record, the type decides how it was stored: both fixed once data exists
        if self.instance and has_records:
            if "key" in data and data["key"] != self.instance.key:
                raise serializers.ValidationError({"key": ["This page has records; the key can't change any more."]})
            if "type" in data and data["type"] != self.instance.type:
                raise serializers.ValidationError({"type": ["This page has records; the type can't change any more. Add a new field instead."]})
        if self.instance and "key" in data and data["key"] != self.instance.key:
            users = field_users(page, self.instance.key, exclude_field_id=self.instance.pk)
            if users:
                raise serializers.ValidationError({"key": [f"Other definitions use '{self.instance.key}': {'; '.join(users)}."]})

        clash = page.fields.filter(key=key)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"key": ["Another field on this page uses this key."]})

        try:
            validators, options = fieldtypes.check_definition(field_type, get("validators", {}), get("options", []))
        except fieldtypes.FieldError as exc:
            detail = exc.args[0]
            raise serializers.ValidationError(
                {k: [v] for k, v in detail.items()} if isinstance(detail, dict) else {"type": [detail]}
            ) from exc
        data["validators"] = validators
        data["options"] = options

        # a deleted field's values stay in old records; re-using its key must fit them, or sorting and editing break
        if has_records and not computed and (self.instance is None or key != self.instance.key):
            stored_values = page.records.filter(data__has_key=key).values_list(f"data__{key}", flat=True)
            for stored in stored_values.iterator():
                try:
                    fieldtypes.clean_value(field_type, stored, options)
                except fieldtypes.FieldError as exc:
                    raise serializers.ValidationError(
                        {"key": [f"Older records still hold values under '{key}' that don't fit this type. Pick another key."]}
                    ) from exc

        reference = get("reference_page")
        is_rollup = bool(fieldtypes.TYPES[field_type].get("rollup"))
        if fieldtypes.TYPES[field_type].get("reference") or is_rollup:
            if reference is None:
                raise serializers.ValidationError({"reference_page": ["Pick the page this field links to." if not is_rollup else "Pick the page whose records are summarised."]})
        else:
            data["reference_page"] = None

        # the parent link: records of this page belong to a record of the linked page (one such link per page)
        parent_link = bool(get("is_parent_link", False)) and bool(fieldtypes.TYPES[field_type].get("reference")) and not is_rollup
        if parent_link and page.fields.filter(is_parent_link=True).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"is_parent_link": ["Another field of this page is already its parent link."]})
        data["is_parent_link"] = parent_link

        # expressions: every name must be a field of this page (or of a linked page, through the link)
        others = [f for f in page.fields.select_related("reference_page") if not self.instance or f.pk != self.instance.pk]
        me = Field(page=page, key=key, type=field_type, reference_page=data.get("reference_page"), expression=get("expression", ""))
        names = _names(page, others + [me])
        for name in CONDITIONS:
            data[name] = _check_expression(get(name, ""), names, name) if (get(name, "") or "").strip() else ""

        if is_rollup:
            data.update(self._check_rollup(page, reference, get("rollup") or {}, validators))
            data.update({"required": False, "required_when": "", "readonly_when": "", "default": None, "expression": ""})
            return data
        data["rollup"] = None

        if computed:
            source = (get("expression", "") or "").strip()
            if not source:
                raise serializers.ValidationError({"expression": ["Enter the formula, e.g. quantity * price."]})
            data["expression"] = _check_expression(source, names, "expression")
            if key in expr.compile_expr(source).names:
                raise serializers.ValidationError({"expression": ["A formula can't use its own field."]})
            result_type = get("result_type") or "decimal"
            if result_type not in fieldtypes.RESULT_TYPES:
                raise serializers.ValidationError({"result_type": [f"Pick one of {', '.join(fieldtypes.RESULT_TYPES)}."]})
            data["result_type"] = result_type
            if result_type != "decimal":
                data["validators"] = {}
            me.expression = source
            from apps.records.context import find_cycle  # noqa: PLC0415

            if cycle := find_cycle(others + [me]):
                raise serializers.ValidationError({"expression": [f"These formulas depend on each other in a circle: {' → '.join(cycle)}."]})
            data["required"] = False
            data["required_when"] = ""
            data["readonly_when"] = ""
            data["default"] = None
            return data
        data["expression"] = ""
        data["result_type"] = ""

        default = get("default")
        if not fieldtypes.is_empty(default) and field_type != "reference":
            try:
                value = fieldtypes.clean_value(field_type, default, options)
                # an unchecked default is fine even with must_be_true: the person still has to tick it
                if not fieldtypes.is_empty(value) and value is not False:
                    fieldtypes.run_validators(field_type, value, {k: v for k, v in validators.items() if k not in ("no_past", "no_future")})
                data["default"] = value
            except fieldtypes.FieldError as exc:
                raise serializers.ValidationError({"default": [f"The default value is not valid: {exc}"]}) from exc
        elif field_type in ("reference", "user", "file"):
            data["default"] = None
        return data

    def _check_rollup(self, page, source, cfg, validators):
        """{"link", "agg", "field", "filter"}: summarise `source` records whose link field points at this page."""
        if not isinstance(cfg, dict):
            raise serializers.ValidationError({"rollup": ["Describe the summary: link, aggregate, field."]})
        links = {f.key: f for f in source.fields.filter(type="reference", reference_page=page)}
        link = cfg.get("link")
        if link not in links:
            hint = ", ".join(links) or f"none: add a link to {page.title} on {source.title} first"
            raise serializers.ValidationError({"rollup": [f"Pick the field on {source.title} that links here ({hint})."]})
        agg = cfg.get("agg", "count")
        if agg not in fieldtypes.ROLLUP_AGGREGATES:
            raise serializers.ValidationError({"rollup": [f"Pick one of {', '.join(fieldtypes.ROLLUP_AGGREGATES)}."]})
        clean = {"link": link, "agg": agg, "field": "", "filter": ""}
        result_type = "integer"
        if agg != "count":
            target = source.fields.filter(key=cfg.get("field")).first()
            numeric = target and (target.type in fieldtypes.NUMERIC or (target.type in ("computed", "rollup") and (target.result_type or "decimal") in fieldtypes.NUMERIC))
            if not numeric:
                raise serializers.ValidationError({"rollup": [f"Pick a number field of {source.title} to {agg}."]})
            clean["field"] = target.key
            kind = target.result_type if target.type in ("computed", "rollup") else target.type
            result_type = "integer" if kind == "integer" and agg != "avg" else "decimal"
        if (text := (cfg.get("filter") or "").strip()):
            names = {**_names(source), "status": None}
            if message := expr.check(text, names):
                raise serializers.ValidationError({"rollup": [f"Filter: {message}"]})
            clean["filter"] = text
        return {"rollup": clean, "result_type": result_type, "validators": validators if result_type == "decimal" else {}}


# ---------------------------------------------------------------- rules


class RuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rule
        fields = ["id", "condition", "message", "field_key", "applies_on", "active", "position"]
        read_only_fields = ["position"]

    def validate(self, data):
        page = self.context["page"] if self.instance is None else self.instance.page
        get = lambda name, fallback=None: data.get(name, getattr(self.instance, name, fallback) if self.instance else fallback)  # noqa: E731
        data["condition"] = _check_expression(get("condition", ""), _names(page), "condition")
        field_key = get("field_key", "")
        if field_key and not page.fields.filter(key=field_key).exists():
            raise serializers.ValidationError({"field_key": ["Pick one of this page's fields."]})
        applies_on = get("applies_on", []) or []
        moves = set(page.status_profile.transitions.values_list("key", flat=True))
        allowed = {"create", "update", "transition"} | {f"transition:{k}" for k in moves}
        if not isinstance(applies_on, list) or any(a not in allowed for a in applies_on):
            raise serializers.ValidationError({"applies_on": [f"Use any of: {', '.join(sorted(allowed))}."]})
        data["applies_on"] = sorted(set(applies_on))
        return data


# ---------------------------------------------------------------- status profiles (workflows)


class StatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Status
        fields = ["key", "label", "category", "color", "is_initial", "owner_can_edit", "locks_record", "allow_delete", "editable_fields"]
        extra_kwargs = {"key": {"validators": []}}

    def validate_color(self, value):
        if not re.match(COLOR_RE, value):
            raise serializers.ValidationError("Use a colour like #3f9a63.")
        return value.lower()

    def validate_editable_fields(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError("A list of field keys.")
        return sorted(set(value))


class TransitionSerializer(serializers.ModelSerializer):
    source = serializers.CharField(allow_null=True, allow_blank=True, required=False)
    target = serializers.CharField()

    class Meta:
        model = Transition
        fields = [
            "key", "label", "source", "target", "min_role", "owner_only", "condition", "require_note", "required_fields",
            "validate", "confirm_text", "style",
        ]
        extra_kwargs = {"key": {"validators": []}}

    def to_representation(self, t):
        data = super().to_representation(t)
        data["source"] = t.source.key if t.source_id else None
        data["target"] = t.target.key
        return data

    def validate_min_role(self, value):
        if value not in ROLES:
            raise serializers.ValidationError(f"Pick one of {', '.join(ROLES)}.")
        return value

    def validate_required_fields(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError("A list of field keys.")
        return sorted(set(value))


class StatusProfileSerializer(serializers.ModelSerializer):
    statuses = StatusSerializer(many=True)
    transitions = TransitionSerializer(many=True, required=False)
    pages = serializers.SerializerMethodField()
    status_counts = serializers.SerializerMethodField()

    class Meta:
        model = StatusProfile
        fields = ["id", "key", "label", "description", "is_system", "statuses", "transitions", "pages", "status_counts", "updated"]
        read_only_fields = ["is_system", "updated"]

    def get_pages(self, profile):
        return [{"slug": p.slug, "title": p.title} for p in profile.pages.all()]

    def get_status_counts(self, profile):
        from apps.records.models import Record  # noqa: PLC0415

        rows = Record.objects.filter(page__status_profile=profile).values("status").annotate(n=Count("id"))
        return {row["status"]: row["n"] for row in rows}

    def validate_key(self, value):
        if self.instance and value != self.instance.key and self.instance.pages.exists():
            raise serializers.ValidationError("Pages use this workflow; its key can't change any more.")
        return value

    def validate(self, data):
        statuses = data.get("statuses")
        if statuses is None:
            if self.instance is None:
                raise serializers.ValidationError({"statuses": ["Add at least one status."]})
            return data
        transitions = data.get("transitions", [])
        if not statuses:
            raise serializers.ValidationError({"statuses": ["Add at least one status."]})
        if len(statuses) > 30 or len(transitions) > 60:
            raise serializers.ValidationError({"statuses": ["At most 30 statuses and 60 moves."]})
        keys = [s["key"] for s in statuses]
        if len(set(keys)) != len(keys):
            raise serializers.ValidationError({"statuses": ["Two statuses use the same key."]})
        if sum(1 for s in statuses if s.get("is_initial")) != 1:
            raise serializers.ValidationError({"statuses": ["Mark exactly one status as the starting status."]})

        # a status that records are in can't disappear (change the page's workflow with a mapping instead)
        if self.instance:
            from apps.records.models import Record  # noqa: PLC0415

            gone = set(self.instance.statuses.values_list("key", flat=True)) - set(keys)
            used = Record.objects.filter(page__status_profile=self.instance, status__in=gone).values("status").annotate(n=Count("id"))
            if used:
                names = ", ".join(f"{row['status']} ({row['n']} records)" for row in used)
                raise serializers.ValidationError({"statuses": [f"Records are still in these statuses: {names}. Move them first."]})

        tkeys = [t["key"] for t in transitions]
        if len(set(tkeys)) != len(tkeys):
            raise serializers.ValidationError({"transitions": ["Two moves use the same key."]})
        pages = list(self.instance.pages.prefetch_related("fields")) if self.instance else []
        names_per_page = [_names(p) for p in pages]
        for t in transitions:
            source = t.get("source") or None
            t["source"] = source
            if source is not None and source not in keys:
                raise serializers.ValidationError({"transitions": [f"Move '{t['label']}': unknown 'from' status {source!r}."]})
            if t["target"] not in keys:
                raise serializers.ValidationError({"transitions": [f"Move '{t['label']}': unknown 'to' status {t['target']!r}."]})
            if source == t["target"]:
                raise serializers.ValidationError({"transitions": [f"Move '{t['label']}' starts and ends in the same status."]})
            condition = (t.get("condition") or "").strip()
            t["condition"] = condition
            if condition:
                for page, names in zip(pages, names_per_page, strict=True) if pages else [(None, None)]:
                    message = expr.check(condition, names)
                    if message:
                        where = f" (page {page.title})" if page else ""
                        raise serializers.ValidationError({"transitions": [f"Move '{t['label']}' condition{where}: {message}"]})

        if self.instance and (problems := profile_field_problems(self.instance, statuses, transitions, pages)):
            text = "; ".join(f"{title}: {', '.join(keys)}" for title, keys in problems.items())
            raise serializers.ValidationError({"statuses": [f"These pages use this workflow but lack the fields: {text}."]})
        return data

    @transaction.atomic
    def _write(self, profile, statuses, transitions):
        existing = {s.key: s for s in profile.statuses.all()}
        profile.transitions.all().delete()  # moves aren't referenced by records: rebuild them
        by_key = {}
        for position, spec in enumerate(statuses):
            status = existing.pop(spec["key"], None) or Status(profile=profile, key=spec["key"])
            for name, value in spec.items():
                setattr(status, name, value)
            status.position = position
            status.save()
            by_key[status.key] = status
        for status in existing.values():  # checked in validate(): no records use them
            status.delete()
        for position, spec in enumerate(transitions):
            spec = dict(spec)
            source = spec.pop("source")
            target = spec.pop("target")
            Transition.objects.create(profile=profile, position=position, source=by_key.get(source) if source else None, target=by_key[target], **spec)
        profile.save()  # bumps `updated`
        return profile

    def create(self, validated):
        statuses = validated.pop("statuses")
        transitions = validated.pop("transitions", [])
        with transaction.atomic():
            profile = StatusProfile.objects.create(**validated)
            return self._write(profile, statuses, transitions)

    def update(self, profile, validated):
        statuses = validated.pop("statuses", None)
        transitions = validated.pop("transitions", None)
        with transaction.atomic():
            for name, value in validated.items():
                setattr(profile, name, value)
            profile.save()
            if statuses is not None:
                if transitions is None:
                    transitions = TransitionSerializer(profile.transitions.select_related("source", "target"), many=True).data
                self._write(profile, statuses, transitions)
        return profile


# ---------------------------------------------------------------- pages


class PageSerializer(serializers.ModelSerializer):
    record_count = serializers.IntegerField(read_only=True, default=0)
    permissions = serializers.SerializerMethodField()
    status_profile = serializers.SlugRelatedField(slug_field="key", queryset=StatusProfile.objects.all(), required=False)
    workflow_enabled = serializers.SerializerMethodField()
    status_map = serializers.DictField(child=serializers.CharField(), write_only=True, required=False)
    number_example = serializers.SerializerMethodField()
    parent = serializers.SlugRelatedField(slug_field="slug", queryset=Page.objects.all(), required=False, allow_null=True)

    class Meta:
        model = Page
        fields = [
            "id", "slug", "title", "description", "parent", "module", "icon", "number_pattern", "number_reset", "number_example",
            "title_field", "status_profile", "workflow_enabled", "status_map", "is_published", "position", "created", "updated",
            "record_count", "permissions",
        ]
        read_only_fields = ["created", "updated"]

    def get_permissions(self, page):
        user = self.context["request"].user
        return {
            "can_create": user.has_role("member"),
            "can_manage_records": user.is_manager,
            "can_design": user.is_admin,
        }

    def get_workflow_enabled(self, page):
        return page.status_profile.transitions.exists()

    def get_number_example(self, page):
        """The number the next record gets (unless someone is faster)."""
        if page.number_reset == "never":
            return page.format_number(page.next_number)
        day = timezone.localdate()
        counter = page.number_counters.filter(period=numbering.period(page.number_reset, day)).first()
        return page.format_number(counter.next_value if counter else 1, day)

    def validate_title_field(self, value):
        if value and (self.instance is None or not self.instance.fields.filter(key=value).exists()):
            raise serializers.ValidationError("Pick one of this page's fields.")
        return value

    def validate_slug(self, value):
        if self.instance and value != self.instance.slug and self.instance.records.exists():
            raise serializers.ValidationError("This page has records; its address can't change any more.")
        return value

    def validate_icon(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError  # noqa: PLC0415

        from .models import validate_icon  # noqa: PLC0415

        try:
            validate_icon(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0]) from exc
        return value

    def validate_number_pattern(self, value):
        try:
            return numbering.check_pattern(value)
        except numbering.PatternError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate(self, data):
        # the page tree: as deep as needed, but never a loop; a sub-page sits in its parent's module
        parent = data.get("parent", getattr(self.instance, "parent", None))
        if parent is not None:
            if self.instance and (parent.pk == self.instance.pk or parent.pk in self.instance.descendant_ids()):
                raise serializers.ValidationError({"parent": ["A page can't be inside itself or one of its own sub-pages."]})
            data["module"] = parent.module

        pattern = data.get("number_pattern", getattr(self.instance, "number_pattern", "{seq:5}"))
        reset = data.get("number_reset", getattr(self.instance, "number_reset", "never"))
        if reset in ("yearly", "monthly") and "{yyyy}" not in pattern and "{yy}" not in pattern:
            raise serializers.ValidationError({"number_pattern": ["Numbers that restart every year need {yyyy} or {yy} in the pattern."]})
        if reset == "monthly" and "{mm}" not in pattern:
            raise serializers.ValidationError({"number_pattern": ["Numbers that restart every month need {mm} in the pattern."]})

        # switching workflow: records in statuses the new one lacks must be mapped onto its statuses
        profile = data.get("status_profile")
        if self.instance and profile and profile.pk != self.instance.status_profile_id:
            new_keys = set(profile.statuses.values_list("key", flat=True))
            in_use = dict(self.instance.records.values_list("status").annotate(n=Count("id")))
            missing = {key: n for key, n in in_use.items() if key not in new_keys}
            status_map = data.get("status_map") or {}
            unmapped = {k: n for k, n in missing.items() if status_map.get(k) not in new_keys}
            if unmapped:
                listed = ", ".join(f"{k} ({n})" for k, n in unmapped.items())
                raise serializers.ValidationError({"status_map": [f"Pick a new status for the records in: {listed}."]})
            data["status_map"] = {k: status_map[k] for k in missing}
            problems = profile_field_problems(profile, profile.statuses.values("editable_fields"), profile.transitions.values("required_fields"), [self.instance])
            if problems:
                raise serializers.ValidationError({"status_profile": [f"This workflow refers to fields this page lacks: {', '.join(next(iter(problems.values())))}."]})
            for t in profile.transitions.exclude(condition=""):
                if message := expr.check(t.condition, _names(self.instance)):
                    raise serializers.ValidationError({"status_profile": [f"Move '{t.label}': {message}"]})
        return data

    def update(self, page, validated):
        status_map = validated.pop("status_map", None) or {}
        with transaction.atomic():
            if status_map:
                from apps.records.models import AuditEvent, Record  # noqa: PLC0415

                actor = self.context["request"].user
                for old, new in status_map.items():
                    records = list(Record.objects.select_for_update().filter(page=page, status=old))
                    AuditEvent.objects.bulk_create([
                        AuditEvent(page=page, record=r, record_number=r.display_number, record_title=r.title, actor=actor,
                                   action=AuditEvent.Action.STATUS, changes={"status": [old, new]}, note="Workflow changed")
                        for r in records
                    ])
                    for r in records:
                        r.status = new
                        r.version += 1
                    Record.objects.bulk_update(records, ["status", "version"])
            page = super().update(page, validated)
            below = page.descendant_ids()
            if below:  # sub-pages follow their top page's module
                Page.objects.filter(pk__in=below).exclude(module=page.module).update(module=page.module)
            return page

    def create(self, validated):
        validated.pop("status_map", None)
        return super().create(validated)


class PageDetailSerializer(PageSerializer):
    """One page with its field definitions, workflow and rules (`fields` can't be a declared attribute: DRF uses that name)."""

    def to_representation(self, page):
        from apps.records.context import Workflow  # noqa: PLC0415

        data = super().to_representation(page)
        data["fields"] = FieldSerializer(page.fields.select_related("reference_page"), many=True).data
        data["workflow"] = Workflow.load(page.status_profile_id).describe()
        data["rules"] = RuleSerializer(page.rules.all(), many=True).data
        user = self.context["request"].user
        visible = (lambda p: True) if user.is_admin else (lambda p: p.is_published)
        data["ancestors"] = [
            {"slug": p.slug, "title": p.title, "icon": p.icon} for p in reversed(page.ancestors()) if visible(p)
        ]
        children = [p for p in page.children.annotate(record_count=Count("records")).order_by("position", "id") if visible(p)]
        below = Page.objects.filter(parent__in=[p.pk for p in children])  # their own sub-pages, counted per child
        if not user.is_admin:
            below = below.filter(is_published=True)
        child_counts = dict(below.values_list("parent").annotate(n=Count("id")))
        data["children"] = [
            {"slug": p.slug, "title": p.title, "icon": p.icon, "description": p.description, "is_published": p.is_published,
             "record_count": p.record_count, "child_count": child_counts.get(p.pk, 0)}
            for p in children
        ]
        if user.is_admin:
            data["status_counts"] = dict(page.records.values_list("status").annotate(n=Count("id")))
        return data
