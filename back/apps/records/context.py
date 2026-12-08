"""Everything the server needs to judge records of one page, loaded once per request:

    ctx = PageContext(page)
    ctx.workflow.can_edit(record, user)
    result = ctx.validate(raw, instance=record, user=user, action="update")

Field conditions (visible_when / required_when / readonly_when), computed fields, page rules and transition
conditions are all expressions (apps/core/expr.py), compiled here once. The checks run in a fixed order:

    1. unknown keys            -> error (keys of computed fields are ignored: the server calculates them)
    2. clean every input value  (fieldtypes.clean_value)
    3. computed fields          in dependency order, so conditions can use them
    4. per field: hidden -> keep the stored value, skip all checks
                  read-only (status or readonly_when) -> a changed value is an error
                  required / required_when, validators, link exists, unique
    5. computed fields again on the final values
    6. page rules (only when 1-5 found nothing)

A definition that was valid when saved but fails at run time (say, division by zero) never blocks people:
a broken condition counts as "not hidden / not required / not read-only", a broken formula gives no value.
"""

import logging
import re
from datetime import date
from decimal import Decimal

from rest_framework import serializers

from apps.builder import fieldtypes
from apps.builder.models import Field, StatusProfile
from apps.core import expr

from .models import Record

log = logging.getLogger(__name__)

BUILTIN_NAMES = {"status": None, "status_category": None, "number": None, "me": {"id", "username", "role"}}


# ---------------------------------------------------------------- workflow


class Workflow:
    """A page's status profile, with the rules that used to be hard-coded on Record."""

    def __init__(self, profile):
        self.profile = profile
        self.statuses = {s.key: s for s in profile.statuses.all()}
        by_id = {s.pk: s for s in self.statuses.values()}
        self.transitions = list(profile.transitions.all())
        for t in self.transitions:  # attach the loaded statuses so nothing queries again
            t.source_status = by_id.get(t.source_id)
            t.target_status = by_id[t.target_id]
        self.initial = next((s for s in self.statuses.values() if s.is_initial), None) or next(iter(self.statuses.values()), None)
        self._compiled = {}

    @classmethod
    def load(cls, profile_id):
        return cls(StatusProfile.objects.prefetch_related("statuses", "transitions").get(pk=profile_id))

    @property
    def has_transitions(self):
        return bool(self.transitions)

    def status(self, key):
        return self.statuses.get(key)

    def label(self, key):
        s = self.statuses.get(key)
        return s.label if s else f"Unknown ({key})"

    def color(self, key):
        s = self.statuses.get(key)
        return s.color if s else "#888888"

    def category(self, key):
        s = self.statuses.get(key)
        return s.category if s else ""

    def can_edit(self, record, user):
        status = self.statuses.get(record.status)
        if not user.has_role("member") or status is None or status.locks_record:
            return False
        return user.is_manager or (record.is_owner(user) and status.owner_can_edit)

    def can_delete(self, record, user):
        if user.is_admin:
            return True
        status = self.statuses.get(record.status)
        if status is None or not user.has_role("member") or status.locks_record or not status.allow_delete:
            return False
        return user.is_manager or (record.is_owner(user) and status.owner_can_edit)

    def editable_keys(self, status_key):
        """None = every field; else the keys the status lets people change."""
        status = self.statuses.get(status_key)
        return set(status.editable_fields) if status and status.editable_fields else None

    def condition(self, transition):
        if transition.pk not in self._compiled:
            try:
                self._compiled[transition.pk] = expr.compile_expr(transition.condition) if transition.condition.strip() else None
            except expr.ExprError:
                log.warning("Broken condition on transition %s", transition)
                self._compiled[transition.pk] = False
        return self._compiled[transition.pk]

    def allowed(self, record, user, env):
        """Transitions `user` may run on `record` now. `env` is a callable building the expression values."""
        moves = []
        for t in self.transitions:
            if t.source_status is not None and t.source_status.key != record.status:
                continue
            if t.target_status.key == record.status or not user.has_role(t.min_role):
                continue
            if t.owner_only and not (user.is_manager or record.is_owner(user)):
                continue
            compiled = self.condition(t)
            if compiled is False:
                continue
            if compiled is not None:
                try:
                    if not expr.is_true(compiled, env()):
                        continue
                except expr.EvalError:
                    continue
            moves.append(t)
        return moves

    def describe(self):
        return {
            "key": self.profile.key,
            "label": self.profile.label,
            "has_transitions": self.has_transitions,
            "statuses": [
                {"key": s.key, "label": s.label, "color": s.color, "category": s.category, "is_initial": s.is_initial}
                for s in self.statuses.values()
            ],
            "transitions": [{"key": t.key, "label": t.label} for t in self.transitions],
        }


# ---------------------------------------------------------------- page context


def names_for(page, fields=None):
    """What expressions on `page` may read: field keys (links with the linked page's keys) and built-ins."""
    fields = fields if fields is not None else list(page.fields.select_related("reference_page"))
    names = dict(BUILTIN_NAMES)
    for f in fields:
        if f.type == "reference" and f.reference_page_id:
            names[f.key] = set(f.reference_page.fields.values_list("key", flat=True))
        else:
            names[f.key] = None
    return names


def typed(field_type, result_type, value):
    """A stored value as the expression language sees it."""
    if value is None:
        return None
    kind = (result_type or "decimal") if field_type in ("computed", "rollup") else field_type
    try:
        if kind == "decimal":
            return Decimal(str(value))
        if kind == "date" and isinstance(value, str):
            return date.fromisoformat(value)
        if kind == "datetime" and isinstance(value, str):
            from django.utils.dateparse import parse_datetime  # noqa: PLC0415

            return parse_datetime(value)
    except (ValueError, ArithmeticError):
        return value
    return value


class Result:
    def __init__(self):
        self.data = {}
        self.errors = {}
        self.hidden = set()
        self.readonly = set()
        self.required = set()
        self.computed = {}

    def error(self, key, message):
        self.errors.setdefault(key, []).append(message)

    def raise_errors(self):
        if self.errors:
            raise serializers.ValidationError({"data": self.errors})

    def preview(self):
        return {
            "errors": self.errors,
            "computed": self.computed,
            "hidden": sorted(self.hidden),
            "readonly": sorted(self.readonly),
            "required": sorted(self.required),
        }


class PageContext:
    def __init__(self, page, workflow=None):
        self.page = page
        self.fields = list(page.fields.select_related("reference_page").order_by("position", "id"))
        self.by_key = {f.key: f for f in self.fields}
        self.workflow = workflow or Workflow.load(page.status_profile_id)
        self.rules = list(page.rules.filter(active=True))
        self._compiled = {}
        self._lookups = 0
        self._ref_cache = {}
        self._ref_types = {}
        self._rollups = {}
        self.computed_order = _computed_order(self.fields)
        self.rollup_fields = [f for f in self.fields if f.type == "rollup"]
        # the link that makes records children of another record (builder Field.is_parent_link), or None
        self.parent_link = next((f for f in self.fields if f.is_parent_link and f.type == "reference" and f.reference_page_id), None)

    # ---- expressions

    def compiled(self, owner, source):
        """The compiled expression for `source`, cached; None when empty, False when broken."""
        source = (source or "").strip()
        if not source:
            return None
        if source not in self._compiled:
            try:
                self._compiled[source] = expr.compile_expr(source)
            except expr.ExprError:
                log.warning("Broken expression on %s: %s", owner, source)
                self._compiled[source] = False
        return self._compiled[source]

    def _load_ref(self, record_id):
        if record_id in self._ref_cache:
            return self._ref_cache[record_id]
        self._lookups += 1
        if self._lookups > expr.MAX_LOOKUPS:
            raise expr.EvalError("Too many linked records read in one go.")
        record = Record.objects.filter(pk=record_id).select_related("page").only("data", "page_id").first()
        data = {}
        if record is not None:
            types = self._ref_types.get(record.page_id)
            if types is None:
                types = self._ref_types[record.page_id] = {f.key: (f.type, f.result_type) for f in record.page.fields.all()}
            data = {key: typed(*types.get(key, ("", "")), value) if key in types else value for key, value in record.data.items()}
        self._ref_cache[record_id] = data
        return data

    def env(self, data, record=None, user=None, status=None):
        values = {}
        for f in self.fields:
            value = data.get(f.key)
            if f.type == "reference" and isinstance(value, int):
                values[f.key] = expr.Ref(value, self._load_ref)
            else:
                values[f.key] = typed(f.type, f.result_type, value)
        status = status if status is not None else (record.status if record else (self.workflow.initial.key if self.workflow.initial else ""))
        values["status"] = status
        values["status_category"] = self.workflow.category(status)
        values["number"] = record.number_text if record else ""
        values["me"] = {"id": user.pk, "username": user.username, "role": user.role} if user else None
        return values

    def check(self, owner, source, env, default):
        """Evaluate a condition; a missing or broken one gives `default`."""
        compiled = self.compiled(owner, source)
        if not compiled:
            return default
        try:
            return expr.is_true(compiled, env)
        except expr.EvalError:
            return default

    def compute(self, data, record=None, user=None, status=None, result=None):
        for f in self.computed_order:
            compiled = self.compiled(f, f.expression)
            value = None
            if compiled:
                try:
                    value = fieldtypes.coerce_result(f.result_type or "decimal", expr.evaluate(compiled, self.env(data, record, user, status)), f.validators)
                except (expr.EvalError, fieldtypes.FieldError):
                    value = None
            data[f.key] = value
            if result is not None:
                result.computed[f.key] = value
        return data

    # ---- rollups: count / sum / ... over the records of another page that link to this record

    def _types(self, page_id):
        if page_id not in self._ref_types:
            self._ref_types[page_id] = {f.key: (f.type, f.result_type) for f in Field.objects.filter(page_id=page_id)}
        return self._ref_types[page_id]

    def rollup_value(self, field, record_id):
        cfg = field.rollup or {}
        agg = cfg.get("agg", "count")
        empty = 0 if agg in ("count", "sum") else None
        if record_id is None or not cfg.get("link") or not field.reference_page_id:
            return fieldtypes.coerce_result(field.result_type or "decimal", empty, field.validators)
        cache_key = (field.pk, record_id)
        if cache_key in self._rollups:
            return self._rollups[cache_key]
        compiled = self.compiled(field, cfg.get("filter", ""))
        types = self._types(field.reference_page_id)
        rows = Record.objects.filter(page_id=field.reference_page_id)
        if Field.objects.filter(page_id=field.reference_page_id, key=cfg["link"], is_parent_link=True).exists():
            rows = rows.filter(parent_id=record_id)  # child records: the indexed column
        else:
            rows = rows.filter(**{f"data__{cfg['link']}": record_id})
        rows = rows.values_list("data", "status")
        count, values = 0, []
        for data, status in rows.iterator(chunk_size=1000):
            if compiled:
                env = {key: typed(*types[key], value) for key, value in data.items() if key in types}
                env["status"] = status
                try:
                    if not expr.is_true(compiled, env):
                        continue
                except expr.EvalError:
                    continue
            elif compiled is False:
                continue
            count += 1
            if agg != "count":
                value = data.get(cfg.get("field"))
                if value is None or isinstance(value, bool):
                    continue
                try:
                    values.append(Decimal(str(value)))
                except ArithmeticError:
                    continue
        if agg == "count":
            result = count
        elif agg == "sum":
            result = sum(values, Decimal(0))
        elif not values:
            result = None
        elif agg == "min":
            result = min(values)
        elif agg == "max":
            result = max(values)
        else:
            result = sum(values, Decimal(0)) / len(values)
        try:
            value = fieldtypes.coerce_result(field.result_type or "decimal", result, field.validators)
        except fieldtypes.FieldError:
            value = None
        self._rollups[cache_key] = value
        return value

    def fill_rollups(self, data, record=None):
        for f in self.rollup_fields:
            data[f.key] = self.rollup_value(f, record.pk if record else None)
        return data

    def derive(self, data, record=None, user=None):
        """Rollups, then formulas: every value the server calculates for a record."""
        self.fill_rollups(data, record)
        return self.compute(data, record, user)

    def allowed_transitions(self, record, user):
        cache = {}

        def env():
            if "env" not in cache:
                cache["env"] = self.env(record.data, record, user)
            return cache["env"]

        return self.workflow.allowed(record, user, env)

    # ---- validation

    def validate(self, raw, instance=None, user=None, action="create", status=None):
        """Clean and check `raw` ({key: value}). On create, missing keys get the field default; on update,
        missing keys keep their stored value (PATCH semantics). Returns a Result (never raises)."""
        result = Result()
        if not isinstance(raw, dict):
            result.error("_", 'Send the values as an object: {"field_key": value}.')
            return result

        for key in raw:
            if key not in self.by_key:
                result.error(key, "This page has no such field.")
        stored = dict(instance.data) if instance else {}
        status = status or (instance.status if instance else (self.workflow.initial.key if self.workflow.initial else ""))

        # 2. clean
        candidate, clean_errors, sent = {}, {}, {}
        for f in self.fields:
            if f.type in ("computed", "rollup"):
                continue
            if f.key in raw:
                value = raw[f.key]
            elif instance is not None:
                value = stored.get(f.key)
            else:
                value = f.default
            try:
                candidate[f.key] = fieldtypes.clean_value(f.type, value, f.options)
                if f.key in raw:
                    sent[f.key] = candidate[f.key]
            except fieldtypes.FieldError as exc:
                clean_errors[f.key] = str(exc)
                candidate[f.key] = stored.get(f.key) if instance else None

        # 3. calculated values, so conditions may use them
        self.fill_rollups(candidate, instance)
        self.compute(candidate, instance, user, status)
        env = self.env(candidate, instance, user, status)

        # 4. per field
        editable = self.workflow.editable_keys(status)
        data = dict(stored)  # keeps values of deleted fields, hidden but not lost
        for f in self.fields:
            if f.type in ("computed", "rollup"):
                continue
            old = stored.get(f.key) if instance else f.default
            if f.visible_when and not self.check(f, f.visible_when, env, True):
                result.hidden.add(f.key)
                if instance is not None:
                    data[f.key] = old
                else:
                    data[f.key] = f.default if f.default is not None else (False if f.type == "boolean" else None)
                continue
            if (editable is not None and f.key not in editable) or (f.readonly_when and self.check(f, f.readonly_when, env, False)):
                result.readonly.add(f.key)
                if f.key in sent and sent[f.key] != _clean_or_none(f, old):
                    result.error(f.key, "You can't change this field now.")
                elif f.key in clean_errors and f.key in raw:
                    result.error(f.key, "You can't change this field now.")
                data[f.key] = old if instance is not None else candidate.get(f.key)
                continue
            required = f.required or (bool(f.required_when) and self.check(f, f.required_when, env, False))
            if required:
                result.required.add(f.key)
            if f.key in clean_errors:
                result.error(f.key, clean_errors[f.key])
                continue
            value = candidate[f.key]
            try:
                if fieldtypes.is_empty(value) and required:  # a checkbox is never empty: use must_be_true
                    raise fieldtypes.FieldError("This field is required.")
                if not fieldtypes.is_empty(value):
                    fieldtypes.run_validators(f.type, value, f.validators)
                    if f.type == "reference" and not Record.objects.filter(page_id=f.reference_page_id, pk=value).exists():
                        raise fieldtypes.FieldError("The linked record doesn't exist.")
                    if f.type == "user" and value != old:
                        from django.contrib.auth import get_user_model  # noqa: PLC0415

                        if not get_user_model().objects.filter(pk=value, is_active=True).exists():
                            raise fieldtypes.FieldError("Pick an active person.")
                    if f.type == "file":
                        self._check_files(f, value, instance, user)
                    if f.validators.get("unique"):
                        lookup = f"data__{f.key}__iexact" if isinstance(value, str) else f"data__{f.key}"
                        clash = Record.objects.filter(page=self.page, **{lookup: value})
                        if instance is not None:
                            clash = clash.exclude(pk=instance.pk)
                        if clash.exists():
                            raise fieldtypes.FieldError(f"Another record already uses this value ({clash.first().display_number}).")
            except fieldtypes.FieldError as exc:
                result.error(f.key, str(exc))
                continue
            data[f.key] = value

        # 5. calculated values from the final input
        self.fill_rollups(data, instance)
        for f in self.rollup_fields:
            result.computed[f.key] = data[f.key]
        self.compute(data, instance, user, status, result)

        # 6. page rules
        if not result.errors:
            env = self.env(data, instance, user, status)
            for rule in self.rules:
                if rule.applies_on and action not in rule.applies_on and not (action.startswith("transition:") and "transition" in rule.applies_on):
                    continue
                if not self.check(rule, rule.condition, env, True):
                    key = rule.field_key if rule.field_key in self.by_key and rule.field_key not in result.hidden else "_"
                    result.error(key, rule.message)

        result.data = data
        return result

    def _check_files(self, field, ids, instance, user):
        from .models import Attachment  # noqa: PLC0415

        found = Attachment.objects.filter(pk__in=ids, page=self.page, field_key=field.key)
        new = found.filter(record__isnull=True, uploaded_by=user)  # someone else's fresh upload can't be claimed
        found = (new | found.filter(record=instance)) if instance else new
        if found.count() != len(ids):
            raise fieldtypes.FieldError("Some files are missing. Upload them again.")


def _clean_or_none(field, value):
    try:
        return fieldtypes.clean_value(field.type, value, field.options)
    except fieldtypes.FieldError:
        return value


def _computed_order(fields):
    """Computed fields sorted so each comes after the computed fields it reads (cycles are refused on save)."""
    computed = {f.key: f for f in fields if f.type == "computed"}
    deps = {}
    for key, f in computed.items():
        try:
            used = set(expr.compile_expr(f.expression).names) if f.expression.strip() else set()
        except expr.ExprError:
            used = set()
        deps[key] = used & set(computed)
    order, done, visiting = [], set(), set()

    def visit(key):
        if key in done or key in visiting:
            return
        visiting.add(key)
        for dep in deps[key]:
            visit(dep)
        visiting.discard(key)
        done.add(key)
        order.append(computed[key])

    for key in computed:
        visit(key)
    return order


def find_cycle(fields):
    """A list of keys forming a cycle between computed fields, or None."""
    computed = {f.key: f for f in fields if f.type == "computed"}
    deps = {}
    for key, f in computed.items():
        try:
            deps[key] = set(expr.compile_expr(f.expression).names) & set(computed) if f.expression.strip() else set()
        except expr.ExprError:
            deps[key] = set()
    state = {}

    def visit(key, path):
        state[key] = 1
        for dep in deps[key]:
            if state.get(dep) == 1:
                return path[path.index(dep):] + [dep] if dep in path else [key, dep]
            if dep not in state and (cycle := visit(dep, path + [dep])):
                return cycle
        state[key] = 2
        return None

    for key in computed:
        if key not in state and (cycle := visit(key, [key])):
            return cycle
    return None


PLACEHOLDER_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def fill(text, record):
    """'Approve {amount}?' with the record's values (plain text; React escapes it)."""
    return PLACEHOLDER_RE.sub(lambda m: str(record.data.get(m.group(1), "") if m.group(1) != "number" else record.number_text), text)
