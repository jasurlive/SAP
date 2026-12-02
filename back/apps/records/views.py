# RECORDS API, always under a page:  /api/pages/<page_slug>/records/...
#   GET    records/                 ?search= &status= &mine=true &field.<key>=value &ordering=-created|number|<key> &page=
#   POST   records/                 {"data": {...}}
#   GET    records/export/          same filters, CSV download
#   GET    records/lookup/          ?search= or ?ids=1,2  -> [{id, number, title}] for link pickers
#   GET    records/<id>/            one record with permissions and resolved links
#   PATCH  records/<id>/            {"data": {...changed keys}, "version": 3}
#   DELETE records/<id>/
#   POST   records/<id>/transition/ {"to": "approved", "note": "", "version": 3}
#   GET    records/<id>/history/    audit trail
import csv

from django.db.models import FloatField
from django.db.models.fields.json import KT
from django.db.models.functions import Cast
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.builder import fieldtypes
from apps.builder.models import Page
from apps.core.pagination import DefaultPagination

from . import services
from .models import Record
from .serializers import event_data, record_data, records_data, resolve_references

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
        for name, value in params.items():
            if name.startswith("field."):
                field = fields.get(name[6:])
                if field is None or field.type not in fieldtypes.FILTERABLE:
                    continue
                if field.type == "boolean":
                    value = value == "true"
                elif field.type == "reference":
                    value = int(value) if value.isdigit() else -1
                qs = qs.filter(**{f"data__{field.key}": value})

        ordering = params.get("ordering", "-number")
        desc = ordering.startswith("-")
        name = ordering.lstrip("-")
        if name in ORDERINGS:
            expr = name
        elif name in fields:
            key = KT(f"data__{name}")
            expr = Cast(key, FloatField()) if fields[name].type in fieldtypes.NUMERIC else key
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
        page = record.page
        return record_data(record, self.request.user, resolve_references(page, [record]))


class RecordListView(PageScopedView):
    def get(self, request, page_slug):
        page = self.get_page()
        paginator = DefaultPagination()
        rows = paginator.paginate_queryset(self.filtered_records(page), request, view=self)
        return paginator.get_paginated_response(records_data(page, rows, request.user))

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
        record = services.transition_record(
            self.get_record(page), request.user, request.data.get("to"), request.data.get("note", ""), request.data.get("version")
        )
        return Response(self.one(record))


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

        def cell(field, record, refs):
            value = record.data.get(field.key)
            if fieldtypes.is_empty(value):
                return ""
            if field.type == "boolean":
                return "Yes" if value else "No"
            if field.type in ("select", "multiselect"):
                labels = {o["value"]: o["label"] for o in field.options}
                return "; ".join(labels.get(v, v) for v in (value if isinstance(value, list) else [value]))
            if field.type == "reference":
                ref = refs.get(field.key, {}).get(value)
                return f"{ref['number']} {ref['title']}".strip() if ref else value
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
            for r in batch:
                yield writer.writerow([_csv_safe(v) for v in (
                    [r.display_number, r.get_status_display()]
                    + [cell(f, r, refs) for f in fields]
                    + [timezone.localtime(r.created).strftime("%Y-%m-%d %H:%M"), r.created_by.display_name if r.created_by else ""]
                )])

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        stamp = timezone.localdate().isoformat()
        response["Content-Disposition"] = f'attachment; filename="{page.slug}-{stamp}.csv"'
        return response
