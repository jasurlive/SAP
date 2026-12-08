# RECORDS API, always under a page:  /api/pages/<page_slug>/records/...
#   GET    records/                 ?search= &status= &mine=true &field.<key>=value &parent=<id>|none &ordering=-created|number|<key> &page=
#   POST   records/                 {"data": {...}}
#   GET    records/export/          same filters, CSV download
#   GET    records/lookup/          ?search= or ?ids=1,2  -> [{id, number, title}] for link pickers
#   GET    records/<id>/            one record with permissions and resolved links
#   PATCH  records/<id>/            {"data": {...changed keys}, "version": 3}
#   DELETE records/<id>/
#   POST   records/preview/         {"data": {...}, "id": optional} -> errors, computed values, hidden / read-only / required
#   POST   records/<id>/transition/ {"transition": "approve", "note": "", "version": 3}  ("to": "<status>" still works)
#   GET    records/<id>/history/    audit trail
#   GET    records/<id>/children/   records inside this one, per page whose parent link points here (?limit=, max 200)
#   (a record's detail has `ancestors`: the records it sits inside, top first)
import csv

from django.db.models import Count, FloatField
from django.db.models.fields.json import KT
from django.db.models.functions import Cast
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.builder import fieldtypes
from apps.builder.models import Field, Page
from apps.builder.serializers import FieldSerializer
from apps.core.pagination import DefaultPagination

from . import services
from .models import Record
from .context import PageContext
from .serializers import event_data, record_data, records_data, resolve_files, resolve_people, resolve_references

ORDERINGS = {"created", "updated", "number", "title", "status"}


class PageScopedView(APIView):
    """Finds the page from the URL; unpublished pages exist only for admins."""

    def get_page(self):
        qs = Page.objects.prefetch_related("fields")
        if not self.request.user.is_admin:
            qs = qs.filter(is_published=True)
        return get_object_or_404(qs, slug=self.kwargs["page_slug"])

    def filtered_records(self, page):
        params = self.request.query_params
        fields = {f.key: f for f in page.fields.all()}
        qs = Record.objects.filter(page=page).select_related("created_by", "updated_by", "page")

        if q := params.get("search", "").strip().lower():
            for word in q.split()[:5]:
                qs = qs.filter(search_text__contains=word)
        if value := params.get("status"):
            qs = qs.filter(status__in=value.split(","))
        if params.get("mine") == "true":
            qs = qs.filter(created_by=self.request.user)
        if value := params.get("parent"):  # records inside a record (parent link); "none" = top level only
            qs = qs.filter(parent=None) if value == "none" else qs.filter(parent_id=int(value) if value.isdigit() else -1)
        for name, value in params.items():
            if name.startswith("field."):
                field = fields.get(name[6:])
                if field is None or field.type not in fieldtypes.FILTERABLE:
                    continue
                if field.type == "boolean":
                    value = value == "true"
                elif field.type == "reference":
                    value = int(value) if value.isdigit() else -1
                elif field.type == "user":
                    value = self.request.user.pk if value == "me" else int(value) if value.isdigit() else -1
                qs = qs.filter(**{f"data__{field.key}": value})

        ordering = params.get("ordering", "-number")
        desc = ordering.startswith("-")
        name = ordering.lstrip("-")
        if name in ORDERINGS:
            expr = name
        elif name in fields:
            key = KT(f"data__{name}")
            numeric = fields[name].type in fieldtypes.NUMERIC or (fields[name].type == "computed" and fields[name].result_type in fieldtypes.NUMERIC)
            expr = Cast(key, FloatField()) if numeric else key
        else:
            expr = "number"
        if isinstance(expr, str):
            qs = qs.order_by(f"-{expr}" if desc else expr, "-id")
        else:
            qs = qs.order_by(expr.desc(nulls_last=True) if desc else expr.asc(nulls_last=True), "-id")
        return qs

    def get_record(self, page):
        return get_object_or_404(Record.objects.select_related("page", "created_by", "updated_by"), page=page, pk=self.kwargs["pk"])

    def one(self, record):
        record.refresh_from_db()
        ctx = PageContext(record.page)
        data = record_data(record, self.request.user, ctx, resolve_references(record.page, [record]))
        data["ancestors"] = self.ancestors(record)
        return data

    def ancestors(self, record):
        """The records this one sits inside, top first: breadcrumbs. Records of pages the person can't see
        are named but not linked."""
        ids = services.ancestor_ids(record.pk)
        found = {r.pk: r for r in Record.objects.filter(pk__in=ids).select_related("page")}
        out = []
        for pk in reversed(ids):
            r = found.get(pk)
            if r is None:
                break
            visible = self.request.user.is_admin or r.page.is_published
            out.append({"id": r.pk, "number": r.display_number, "title": r.title,
                        "page": {"slug": r.page.slug, "title": r.page.title, "icon": r.page.icon} if visible else None})
        return out


class RecordListView(PageScopedView):
    def get(self, request, page_slug):
        page = self.get_page()
        paginator = DefaultPagination()
        rows = paginator.paginate_queryset(self.filtered_records(page), request, view=self)
        return paginator.get_paginated_response(records_data(PageContext(page), rows, request.user))

    def post(self, request, page_slug):
        page = self.get_page()
        record = services.create_record(page, request.user, request.data.get("data"))
        return Response(self.one(record), status=status.HTTP_201_CREATED)


class RecordDetailView(PageScopedView):
    def get(self, request, page_slug, pk):
        page = self.get_page()
        return Response(self.one(self.get_record(page)))

    def patch(self, request, page_slug, pk):
        page = self.get_page()
        record = services.update_record(self.get_record(page), request.user, request.data.get("data", {}), request.data.get("version"))
        return Response(self.one(record))

    def delete(self, request, page_slug, pk):
        page = self.get_page()
        services.delete_record(self.get_record(page), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecordTransitionView(PageScopedView):
    def post(self, request, page_slug, pk):
        page = self.get_page()
        key = request.data.get("transition")
        record = services.transition_record(
            self.get_record(page), request.user, key=key if isinstance(key, str) else None,
            note=request.data.get("note", ""), version=request.data.get("version"), to=request.data.get("to"),
        )
        return Response(self.one(record))


class RecordChildrenView(PageScopedView):
    """Records inside this one: per page whose parent link points at this page, its records whose parent is
    this record, oldest first (the order lines were added in), with the page's list columns. `inside` counts
    each row's own children, so the browser can show that it goes deeper."""

    def get(self, request, page_slug, pk):
        page = self.get_page()
        record = self.get_record(page)
        try:
            limit = max(1, min(200, int(request.query_params.get("limit", 50))))
        except ValueError:
            limit = 50
        links = Field.objects.filter(type="reference", reference_page=page, is_parent_link=True).select_related("page", "page__status_profile")
        if not request.user.is_admin:
            links = links.filter(page__is_published=True)
        out = []
        for link in links.order_by("page__position", "page__id"):
            child_page = link.page
            ctx = PageContext(child_page)
            qs = Record.objects.filter(page=child_page, parent=record).select_related("created_by", "updated_by", "page").order_by("number")
            rows = records_data(ctx, qs[:limit], request.user)
            inside = dict(Record.objects.filter(parent_id__in=[r["id"] for r in rows]).values_list("parent_id").annotate(n=Count("id")))
            for row in rows:
                row["inside"] = inside.get(row["id"], 0)
            columns = [f for f in ctx.fields if f.show_in_list and f.key not in (child_page.title_field, link.key)]
            out.append({
                "page": {"slug": child_page.slug, "title": child_page.title, "icon": child_page.icon,
                         "title_field": child_page.title_field, "workflow_enabled": ctx.workflow.has_transitions},
                "field": {"key": link.key, "label": link.label},
                "title_label": ctx.by_key[child_page.title_field].label if child_page.title_field in ctx.by_key else "",
                "columns": FieldSerializer(columns[:6], many=True).data,
                "count": qs.count(),
                "can_create": request.user.has_role("member"),
                "records": rows,
            })
        return Response(out)


class RecordRelatedView(PageScopedView):
    """Records on other pages that link to this one ("Repair cases of this unit"), newest first, per link field.
    Only pages the person may see; the browser offers "+ New" with the link filled in. Parent links are left
    out: their records show as child tables (RecordChildrenView)."""

    def get(self, request, page_slug, pk):
        page = self.get_page()
        record = self.get_record(page)
        links = (Field.objects.filter(type="reference", reference_page=page, is_parent_link=False)
                 .select_related("page").order_by("page__title", "position"))
        if not request.user.is_admin:
            links = links.filter(page__is_published=True)
        out = []
        for link in links:
            qs = Record.objects.filter(page=link.page, **{f"data__{link.key}": record.pk}).order_by("-number")
            ctx = PageContext(link.page)
            rows = list(qs[:10])
            out.append({
                "page": {"slug": link.page.slug, "title": link.page.title, "icon": link.page.icon},
                "field": {"key": link.key, "label": link.label},
                "count": qs.count(),
                "can_create": request.user.has_role("member"),
                "records": [
                    {"id": r.pk, "number": r.number_text, "title": r.title, "status": r.status,
                     "status_label": ctx.workflow.label(r.status), "status_color": ctx.workflow.color(r.status),
                     "workflow": ctx.workflow.has_transitions, "updated": r.updated}
                    for r in rows
                ],
            })
        return Response(out)


class RecordPreviewView(PageScopedView):
    """The form calls this while people type: the same checks as saving, nothing is stored."""

    def post(self, request, page_slug):
        page = self.get_page()
        instance = None
        if record_id := request.data.get("id"):
            instance = get_object_or_404(Record, page=page, pk=record_id) if str(record_id).isdigit() else None
        return Response(services.preview(page, request.user, request.data.get("data", {}), instance))


class RecordHistoryView(PageScopedView):
    def get(self, request, page_slug, pk):
        page = self.get_page()
        record = self.get_record(page)
        events = record.events.select_related("actor")[:200]
        return Response([event_data(e, page) for e in events])


class RecordLookupView(PageScopedView):
    """Small list for link pickers: number + title only."""

    def get(self, request, page_slug):
        page = self.get_page()
        qs = Record.objects.filter(page=page).select_related("page")
        if ids := request.query_params.get("ids"):
            qs = qs.filter(pk__in=[int(i) for i in ids.split(",") if i.isdigit()][:50])
        elif q := request.query_params.get("search", "").strip().lower():
            for word in q.split()[:5]:
                qs = qs.filter(search_text__contains=word)
        return Response([{"id": r.pk, "number": r.display_number, "title": r.title} for r in qs.order_by("-number")[:20]])


def _csv_safe(value):
    # a cell starting with = + - @ is run as a formula by Excel: prefix it so it stays text
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class _Echo:
    def write(self, value):
        return value


class RecordExportView(PageScopedView):
    def get(self, request, page_slug):
        page = self.get_page()
        fields = list(page.fields.all())
        qs = self.filtered_records(page)
        workflow = PageContext(page).workflow

        people, files = {}, {}

        def cell(field, record, refs):
            value = record.data.get(field.key)
            if fieldtypes.is_empty(value):
                return ""
            if field.type == "boolean" or isinstance(value, bool):
                return "Yes" if value else "No"
            if field.type in ("select", "multiselect"):
                labels = {o["value"]: o["label"] for o in field.options}
                return "; ".join(labels.get(v, v) for v in (value if isinstance(value, list) else [value]))
            if field.type == "reference":
                ref = refs.get(field.key, {}).get(value)
                return f"{ref['number']} {ref['title']}".strip() if ref else value
            if field.type == "user":
                return people.get(value, {}).get("name", value)
            if field.type == "file":
                return "; ".join(files.get(i, {}).get("name", "?") for i in value)
            return value

        def rows():
            writer = csv.writer(_Echo())
            yield "﻿"  # BOM: Excel opens UTF-8 correctly
            yield writer.writerow(["Number", "Status"] + [f.label for f in fields] + ["Created", "Created by"])
            batch = []
            for record in qs.iterator(chunk_size=500):
                batch.append(record)
                if len(batch) == 500:
                    yield from _write(batch)
                    batch = []
            yield from _write(batch)

        def _write(batch):
            if not batch:
                return
            writer = csv.writer(_Echo())
            refs = resolve_references(page, batch)
            people.clear()
            people.update(resolve_people(page, batch))
            files.clear()
            files.update({f["id"]: f for infos in resolve_files(page, batch).values() for f in infos})
            for r in batch:
                yield writer.writerow([_csv_safe(v) for v in (
                    [r.display_number, workflow.label(r.status)]
                    + [cell(f, r, refs) for f in fields]
                    + [timezone.localtime(r.created).strftime("%Y-%m-%d %H:%M"), r.created_by.display_name if r.created_by else ""]
                )])

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        stamp = timezone.localdate().isoformat()
        response["Content-Disposition"] = f'attachment; filename="{page.slug}-{stamp}.csv"'
        return response
