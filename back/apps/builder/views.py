# PAGE BUILDER API (admins change, everyone logged in reads published pages)
#   GET    /api/builder/schema/                   field types, validators and icons for the builder UI
#   GET    /api/pages/                            pages (published only unless admin), with record counts
#   POST   /api/pages/                            {"slug", "title", ...}
#   GET    /api/pages/<slug>/                     one page with its fields
#   PATCH  /api/pages/<slug>/
#   DELETE /api/pages/<slug>/[?force=true]        force also deletes its records
#   POST   /api/pages/<slug>/fields/              add a field
#   POST   /api/pages/<slug>/fields/reorder/      {"order": [field ids]}
#   PATCH  /api/fields/<id>/   DELETE /api/fields/<id>/
from django.db import transaction
from django.db.models import Count, Max
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminOrReadOnly, IsAdminRole

from . import fieldtypes
from .models import ICONS, Field, Page
from .serializers import FieldSerializer, PageDetailSerializer, PageSerializer


@api_view(["GET"])
def schema(request):
    return Response({
        **fieldtypes.describe(),
        "icons": ICONS,
        "widths": [{"value": v, "label": str(label)} for v, label in Field.Width.choices],
    })


class PageViewSet(viewsets.ModelViewSet):
    lookup_field = "slug"
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None  # a company has tens of pages, not thousands

    def get_queryset(self):
        qs = Page.objects.annotate(record_count=Count("records", distinct=True))
        if not self.request.user.is_admin:
            qs = qs.filter(is_published=True)
        return qs

    def get_serializer_class(self):
        return PageSerializer if self.action == "list" else PageDetailSerializer

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        page = self.get_object()
        users = Field.objects.filter(reference_page=page).exclude(page=page).select_related("page")
        if users.exists():
            names = ", ".join(sorted({f"{f.page.title} → {f.label}" for f in users}))
            return Response({"detail": f"Other pages link to this one ({names}). Remove those fields first."}, status=status.HTTP_409_CONFLICT)
        count = page.records.count()
        if count and request.query_params.get("force") != "true":
            return Response(
                {"detail": f"This page has {count} records. Unpublish it to hide it, or delete with force to remove the records too.", "record_count": count},
                status=status.HTTP_409_CONFLICT,
            )
        with transaction.atomic():
            Field.objects.filter(page=page, reference_page=page).update(reference_page=None)  # self links
            page.records.all().delete()
            page.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="fields", permission_classes=[IsAdminRole])
    def add_field(self, request, slug=None):
        page = self.get_object()
        serializer = FieldSerializer(data=request.data, context={"request": request, "page": page})
        serializer.is_valid(raise_exception=True)
        position = (page.fields.aggregate(m=Max("position"))["m"] or 0) + 1
        field = serializer.save(page=page, position=position)
        if not page.title_field and field.type in ("text", "email"):
            page.title_field = field.key  # first text field names the records until the admin picks another
            page.save(update_fields=["title_field", "updated"])
        return Response(FieldSerializer(field).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="fields/reorder", permission_classes=[IsAdminRole])
    def reorder_fields(self, request, slug=None):
        page = self.get_object()
        order = request.data.get("order")
        ids = set(page.fields.values_list("id", flat=True))
        if not isinstance(order, list) or len(order) != len(ids) or set(order) != ids:
            raise ValidationError({"order": ["Send every field id of this page exactly once."]})
        with transaction.atomic():
            for position, field_id in enumerate(order, start=1):
                Field.objects.filter(pk=field_id).update(position=position)
        return Response(PageDetailSerializer(self.get_object(), context={"request": request}).data)


class FieldViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = FieldSerializer
    permission_classes = [IsAdminRole]
    queryset = Field.objects.select_related("page", "reference_page")

    def perform_destroy(self, field):
        page = field.page
        with transaction.atomic():
            field.delete()  # values stay inside old records' data, hidden; re-adding the same key shows them again
            if page.title_field == field.key:
                page.title_field = ""
                page.save(update_fields=["title_field", "updated"])
