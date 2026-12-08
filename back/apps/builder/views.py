# PAGE BUILDER API (admins change, everyone logged in reads published pages)
#   GET    /api/builder/schema/                   field types, validators and icons for the builder UI
#   GET    /api/pages/                            pages (published only unless admin), with record counts and `parent`
#   POST   /api/pages/                            {"slug", "title", "parent"?: "<slug>", ...}  pages nest as deep as needed
#   GET    /api/pages/<slug>/                     one page with its fields, `ancestors` and `children` (sub-pages)
#   PATCH  /api/pages/<slug>/
#   DELETE /api/pages/<slug>/[?force=true]        force also deletes its records; refused while it has sub-pages
#   POST   /api/pages/reorder/                    {"order": [every page slug]}: the menu order, modules included
#   POST   /api/pages/<slug>/fields/              add a field
#   POST   /api/pages/<slug>/fields/reorder/      {"order": [field ids]}
#   PATCH  /api/fields/<id>/   DELETE /api/fields/<id>/      (delete refused while expressions or workflows use it)
#   GET    /api/pages/<slug>/rules/   POST  ...rules/          cross-field rules: {"condition", "message", "field_key", "applies_on"}
#   PATCH  /api/rules/<id>/   DELETE /api/rules/<id>/
#   GET    /api/status-profiles/      POST  /api/status-profiles/          workflows: statuses + moves, sent as a whole
#   GET    /api/status-profiles/<key>/  PUT / PATCH / DELETE          (delete refused while pages use it)
#   GET    /api/icons/   POST (admin, multipart "file" or JSON "svg")   PATCH/DELETE /api/icons/<id>/   uploaded SVG icons
#   GET    /api/builder/templates/   POST /api/builder/templates/<key>/install/   whole apps from apps/builder/app_templates/
#   POST   /api/builder/check-expression/   {"expression", "page"?} -> {"ok", "error"}
from django.db import transaction
from django.db.models import Count, Max
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import IsAdminOrReadOnly, IsAdminRole
from apps.core import expr

from . import fieldtypes, numbering, packages
from . import svg as svg_tools
from .models import ICON_PACKS, ICONS, Field, IconAsset, Page, Rule, Status, StatusProfile, Transition
from .serializers import ROLES, FieldSerializer, PageDetailSerializer, PageSerializer, RuleSerializer, StatusProfileSerializer
from .usage import field_users


@api_view(["GET"])
def schema(request):
    return Response({
        **fieldtypes.describe(),
        "icons": ICONS,
        "icon_packs": ICON_PACKS,
        "widths": [{"value": v, "label": str(label)} for v, label in Field.Width.choices],
        "functions": expr.describe(),
        "roles": ROLES,
        "status_categories": [{"value": v, "label": str(label)} for v, label in Status.Category.choices],
        "transition_styles": [{"value": v, "label": str(label)} for v, label in Transition.Style.choices],
        "number_tokens": sorted(numbering.TOKENS),
    })


@api_view(["GET"])
@permission_classes([IsAdminRole])
def templates(request):
    return Response(packages.available())


@api_view(["POST"])
@permission_classes([IsAdminRole])
def install_template(request, key):
    try:
        package = packages.read_template(key)
    except packages.PackageError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
    return Response(packages.install_or_400(package, request.user), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAdminRole])
def check_expression(request):
    """The builder's "check" button: is this expression valid on this page? With `sample`, also its value
    for the page's latest record (or an empty one)."""
    source = request.data.get("expression", "")
    page = Page.objects.filter(slug=request.data.get("page", "")).first()
    from apps.records.context import PageContext, names_for  # noqa: PLC0415

    message = expr.check(source, names_for(page) if page else None)
    if message:
        return Response({"ok": False, "error": message})
    value = None
    if page:
        ctx = PageContext(page)
        record = page.records.order_by("-number").first()
        try:
            value = expr.evaluate(expr.compile_expr(source), ctx.env(record.data if record else {}, record, request.user))
            value = None if value is None else value if isinstance(value, (bool, int, str)) else str(value)
        except expr.EvalError as exc:
            return Response({"ok": True, "error": None, "sample": None, "sample_error": str(exc)})
    return Response({"ok": True, "error": None, "sample": value, "sample_record": bool(page and page.records.exists())})


class PageViewSet(viewsets.ModelViewSet):
    lookup_field = "slug"
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None  # a company has tens of pages, not thousands

    def get_queryset(self):
        # explicit order_by: Django drops Meta.ordering from GROUP BY queries such as this count
        qs = Page.objects.select_related("status_profile", "parent").annotate(record_count=Count("records", distinct=True)).order_by("position", "id")
        if not self.request.user.is_admin:
            qs = qs.filter(is_published=True)
        return qs

    def get_serializer_class(self):
        return PageSerializer if self.action == "list" else PageDetailSerializer

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, position=next_page_position())

    @action(detail=False, methods=["post"], url_path="reorder", permission_classes=[IsAdminRole])
    def reorder(self, request):
        """The sidebar / launchpad order. Pages of one module are kept together, in the order of their first page."""
        order = request.data.get("order")
        slugs = set(Page.objects.values_list("slug", flat=True))
        if not isinstance(order, list) or len(order) != len(slugs) or set(order) != slugs:
            raise ValidationError({"order": ["Send every page slug exactly once."]})
        module_of = dict(Page.objects.values_list("slug", "module"))
        first = {}  # module -> where its first page appears in the order sent
        for i, slug in enumerate(order):
            first.setdefault(module_of[slug], i)
        grouped = sorted(order, key=lambda slug: first[module_of[slug]])  # stable: pages keep their order inside a module
        with transaction.atomic():
            for position, slug in enumerate(grouped, start=1):
                Page.objects.filter(slug=slug).update(position=position)
        return Response(PageSerializer(self.get_queryset(), many=True, context={"request": request}).data)

    def destroy(self, request, *args, **kwargs):
        page = self.get_object()
        if page.children.exists():
            names = ", ".join(page.children.values_list("title", flat=True)[:10])
            return Response({"detail": f"This page has sub-pages ({names}). Move or delete them first."}, status=status.HTTP_409_CONFLICT)
        users = Field.objects.filter(reference_page=page).exclude(page=page).select_related("page")  # links and summaries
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
        if field.is_parent_link:
            _sync_parents(page)
        _recalculate_if_derived(field)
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

    @action(detail=True, methods=["get", "post"], url_path="rules", permission_classes=[IsAdminOrReadOnly])
    def rules(self, request, slug=None):
        page = self.get_object()
        if request.method == "GET":
            return Response(RuleSerializer(page.rules.all(), many=True).data)
        serializer = RuleSerializer(data=request.data, context={"request": request, "page": page})
        serializer.is_valid(raise_exception=True)
        position = (page.rules.aggregate(m=Max("position"))["m"] or 0) + 1
        rule = serializer.save(page=page, position=position)
        return Response(RuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class FieldViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = FieldSerializer
    permission_classes = [IsAdminRole]
    queryset = Field.objects.select_related("page", "reference_page")

    def perform_update(self, serializer):
        was = (serializer.instance.is_parent_link, serializer.instance.reference_page_id)
        field = serializer.save()
        if field.is_parent_link or was[0]:
            if was != (field.is_parent_link, field.reference_page_id):
                _sync_parents(field.page)
        _recalculate_if_derived(field)

    def perform_destroy(self, field):
        page = field.page
        users = field_users(page, field.key, exclude_field_id=field.pk)
        if users:
            raise Conflict(f"'{field.label}' is still used by: {'; '.join(users)}. Change those first.")
        with transaction.atomic():
            field.delete()  # values stay inside old records' data, hidden; re-adding the same key shows them again
            if field.is_parent_link:
                _sync_parents(page)
            if page.title_field == field.key:
                page.title_field = ""
                page.save(update_fields=["title_field", "updated"])


def next_page_position():
    return (Page.objects.aggregate(m=Max("position"))["m"] or 0) + 1


def _sync_parents(page):
    """The page's parent link changed: its records' Record.parent follows (records inside records)."""
    from apps.records.services import sync_parents  # noqa: PLC0415

    sync_parents(page)


def _recalculate_if_derived(field):
    """A formula or summary was added or changed: existing records get their values now."""
    if field.type in ("computed", "rollup"):
        from apps.records.services import recalculate_page  # noqa: PLC0415

        recalculate_page(field.page)


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


class RuleViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = RuleSerializer
    permission_classes = [IsAdminRole]
    queryset = Rule.objects.select_related("page")


class StatusProfileViewSet(viewsets.ModelViewSet):
    """Workflows. Everyone signed in may read them (pages show their statuses); admins change them."""

    lookup_field = "key"
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    serializer_class = StatusProfileSerializer
    queryset = StatusProfile.objects.prefetch_related("statuses", "transitions__source", "transitions__target", "pages")

    def destroy(self, request, *args, **kwargs):
        profile = self.get_object()
        if profile.is_system:
            return Response({"detail": "Built-in workflows can be changed but not deleted."}, status=status.HTTP_409_CONFLICT)
        if profile.pages.exists():
            names = ", ".join(profile.pages.values_list("title", flat=True))
            return Response({"detail": f"These pages use this workflow: {names}. Give them another one first."}, status=status.HTTP_409_CONFLICT)
        profile.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class IconAssetViewSet(viewsets.ModelViewSet):
    """Uploaded SVG icons: cleaned on upload, sent inline (they are a few KB) so the browser can draw them
    in the text colour without another request."""

    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    queryset = IconAsset.objects.all()

    def get_serializer_class(self):
        from rest_framework import serializers as s  # noqa: PLC0415

        class IconSerializer(s.ModelSerializer):
            class Meta:
                model = IconAsset
                fields = ["id", "name", "svg", "colored", "created"]
                read_only_fields = ["svg", "created"]

        return IconSerializer

    def create(self, request, *args, **kwargs):
        upload = request.FILES.get("file")
        text = upload.read(svg_tools.MAX_BYTES + 1) if upload else request.data.get("svg", "")
        try:
            clean = svg_tools.sanitize(text)
        except svg_tools.SvgError as exc:
            raise ValidationError({"svg": [str(exc)]}) from exc
        default_name = (upload.name.rsplit(".", 1)[0] if upload else "icon")[:60]
        name = (request.data.get("name") or default_name).strip()[:60] or "icon"
        colored = str(request.data.get("colored", "")).lower() in ("1", "true", "yes", "on")
        icon = IconAsset.objects.create(name=name, svg=clean, colored=colored, created_by=request.user)
        return Response(self.get_serializer(icon).data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        icon = self.get_object()
        users = list(Page.objects.filter(icon=f"asset:{icon.pk}").values_list("title", flat=True))
        if users:
            return Response({"detail": f"These pages use this icon: {', '.join(users)}. Pick another icon for them first."}, status=status.HTTP_409_CONFLICT)
        icon.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
