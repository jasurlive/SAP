"""App templates: whole apps (workflows, pages, fields, formulas, summaries, rules) described as data.

    {"format": 1, "key": "repair_lab", "title": "...", "description": "...",
     "workflows": [{"key", "label", "statuses": [...], "transitions": [...]}],         # as PUT /status-profiles/
     "pages": [{"slug", "title", "parent"?, "module", "icon", "status_profile", "number_pattern", "number_reset",
                "title_field", "fields": [...as POST /pages/<slug>/fields/], "rules": [...]}]}

`parent` is the slug of another page (in the template or already installed): the page goes inside it.
A field with "is_parent_link": true makes its records children of the linked record.

Installing goes through the same serializers as the builder UI, so a template can't create anything the
builder would refuse. Everything happens in one transaction: a broken template leaves nothing behind.
Pages and workflows that already exist (same slug / key) are left untouched, so installing twice is safe.

    GET  /api/builder/templates/                   the templates shipped in apps/builder/app_templates/
    POST /api/builder/templates/<key>/install/     admin
    python manage.py load_app path/to/app.json
"""

import json
from pathlib import Path

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Max
from rest_framework import serializers

from . import numbering
from .models import Page, StatusProfile

FORMAT = 1
TEMPLATES_DIR = Path(__file__).resolve().parent / "app_templates"
PAGE_KEYS = {"slug", "title", "description", "module", "icon", "number_pattern", "number_reset"}


class PackageError(ValueError):
    pass


def available():
    out = []
    for path in sorted(TEMPLATES_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out.append({
            "key": data["key"], "title": data["title"], "description": data.get("description", ""),
            "pages": [{"slug": p["slug"], "title": p["title"], "icon": p.get("icon", "grid"), "module": p.get("module", "")} for p in data["pages"]],
            "installed": [p["slug"] for p in data["pages"] if Page.objects.filter(slug=p["slug"]).exists()],
        })
    return out


def read_template(key):
    for path in TEMPLATES_DIR.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("key") == key:
            return data
    raise PackageError(f"No template {key!r}.")


def _errors(serializer):
    return "; ".join(f"{k}: {' '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in serializer.errors.items())


def install(package, user):
    """Create the package's workflows and pages. Returns {"created": [...], "skipped": [...]}."""
    from .serializers import FieldSerializer, RuleSerializer, StatusProfileSerializer  # noqa: PLC0415

    if package.get("format") != FORMAT:
        raise PackageError(f"Unsupported template format {package.get('format')!r}.")
    created, skipped = [], []
    with transaction.atomic():
        for wf in package.get("workflows", []):
            if StatusProfile.objects.filter(key=wf["key"]).exists():
                skipped.append(f"workflow {wf['key']}")
                continue
            s = StatusProfileSerializer(data=wf)
            if not s.is_valid():
                raise PackageError(f"Workflow {wf['key']}: {_errors(s)}")
            s.save()
            created.append(f"workflow {wf['key']}")

        pages = []
        for spec in package["pages"]:
            if Page.objects.filter(slug=spec["slug"]).exists():
                skipped.append(f"page {spec['slug']}")
                continue
            position = (Page.objects.aggregate(m=Max("position"))["m"] or 0) + 1  # new pages go to the end of the menu
            page = Page(**{k: v for k, v in spec.items() if k in PAGE_KEYS}, is_published=True, created_by=user, position=position)
            try:
                numbering.check_pattern(page.number_pattern)
            except numbering.PatternError as exc:
                raise PackageError(f"Page {page.slug}: {exc}") from exc
            page.status_profile = StatusProfile.objects.get(key=spec.get("status_profile", "simple"))
            try:
                page.full_clean(exclude=["status_profile", "created_by"])
            except DjangoValidationError as exc:
                raise PackageError(f"Page {page.slug}: {'; '.join(exc.messages)}") from exc
            page.save()
            pages.append((page, spec))
            created.append(f"page {page.slug}")

        def add_field(page, position, spec):
            s = FieldSerializer(data=spec, context={"page": page})
            if not s.is_valid():
                return _errors(s)
            s.save(page=page, position=position)
            return None

        # plain fields first (links need their target pages), then formulas and summaries, which read them;
        # derived fields may read each other across pages, so retry until nothing more can be added
        pending = []
        for page, spec in pages:
            for position, field in enumerate(spec.get("fields", []), start=1):
                if field["type"] in ("computed", "rollup"):
                    pending.append((page, position, field))
                elif error := add_field(page, position, field):
                    raise PackageError(f"{page.slug}.{field['key']}: {error}")
        while pending:
            errors, left = [], []
            for page, position, field in pending:
                if error := add_field(page, position, field):
                    left.append((page, position, field))
                    errors.append(f"{page.slug}.{field['key']}: {error}")
            if len(left) == len(pending):
                raise PackageError(" | ".join(errors))
            pending = left

        for page, spec in pages:
            if parent_slug := spec.get("parent"):
                parent = Page.objects.filter(slug=parent_slug).first()
                if parent is None or parent.pk == page.pk:
                    raise PackageError(f"Page {page.slug}: no parent page {parent_slug!r}.")
                page.parent = parent
                page.save(update_fields=["parent"])
        for page, spec in pages:  # modules follow the top page of each tree
            seen, top = {page.pk}, page
            while top.parent_id:
                if top.parent_id in seen:
                    raise PackageError(f"Page {page.slug}: its parent pages make a loop.")
                seen.add(top.parent_id)
                top = Page.objects.get(pk=top.parent_id)
            if top.pk != page.pk and page.module != top.module:
                page.module = top.module
                page.save(update_fields=["module"])

        for page, spec in pages:
            if title_field := spec.get("title_field"):
                page.title_field = title_field
                page.save(update_fields=["title_field"])
            for position, rule in enumerate(spec.get("rules", []), start=1):
                s = RuleSerializer(data=rule, context={"page": page})
                if not s.is_valid():
                    raise PackageError(f"{page.slug} rule '{rule.get('message')}': {_errors(s)}")
                s.save(page=page, position=position)
    return {"created": created, "skipped": skipped}


def install_or_400(package, user):
    try:
        return install(package, user)
    except PackageError as exc:
        raise serializers.ValidationError({"detail": str(exc)}) from exc
