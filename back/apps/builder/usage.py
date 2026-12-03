"""Who uses a field or a status: deleting or renaming something that is still referenced is refused with a list."""

from apps.core import expr

from .models import Field, Page, Rule, StatusProfile


def _reads(source, name, attr=None):
    """Does expression `source` read `name` (or `name.attr` when attr is given)?"""
    if not (source or "").strip():
        return False
    try:
        names = expr.compile_expr(source).names
    except expr.ExprError:
        return False
    if attr is None:
        return name in names
    return attr in names.get(name, set())


def field_users(page: Page, key: str, exclude_field_id=None):
    """Human-readable places that read field `key` of `page`."""
    found = []
    for f in page.fields.exclude(pk=exclude_field_id):
        for what in ("visible_when", "required_when", "readonly_when", "expression"):
            if _reads(getattr(f, what), key):
                found.append(f"field '{f.label}' ({what.replace('_', ' ')})")
    for rule in page.rules.all():
        if _reads(rule.condition, key) or rule.field_key == key:
            found.append(f"rule '{rule.message}'")
    profile = page.status_profile
    for t in profile.transitions.all():
        if _reads(t.condition, key) or key in t.required_fields:
            found.append(f"move '{t.label}' of the {profile.label} workflow")
    for s in profile.statuses.all():
        if key in s.editable_fields:
            found.append(f"status '{s.label}' of the {profile.label} workflow (editable fields)")
    # summaries on other pages that count or add up this page's records
    for summary in Field.objects.filter(type="rollup", reference_page=page).select_related("page").exclude(pk=exclude_field_id):
        cfg = summary.rollup or {}
        if key in (cfg.get("link"), cfg.get("field")) or _reads(cfg.get("filter", ""), key):
            found.append(f"{summary.page.title}: summary '{summary.label}'")
    # other pages reading it through a link: customer.segment
    for link in Field.objects.filter(reference_page=page, type="reference").select_related("page"):
        for f in link.page.fields.exclude(pk=exclude_field_id):
            for what in ("visible_when", "required_when", "readonly_when", "expression"):
                if _reads(getattr(f, what), link.key, key):
                    found.append(f"{link.page.title}: field '{f.label}'")
        for rule in Rule.objects.filter(page=link.page):
            if _reads(rule.condition, link.key, key):
                found.append(f"{link.page.title}: rule '{rule.message}'")
    return sorted(set(found))


def profile_field_problems(profile: StatusProfile, statuses, transitions, pages=None):
    """Field keys the profile refers to that some page using it lacks: {"page title": [keys]}."""
    pages = pages if pages is not None else list(profile.pages.prefetch_related("fields"))
    wanted = set()
    for s in statuses:
        wanted |= set(s.get("editable_fields") or [])
    for t in transitions:
        wanted |= set(t.get("required_fields") or [])
    problems = {}
    for page in pages:
        keys = {f.key for f in page.fields.all()}
        missing = sorted(wanted - keys)
        if missing:
            problems[page.title] = missing
    return problems
