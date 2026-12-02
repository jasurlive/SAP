from rest_framework import serializers

from . import fieldtypes
from .models import Field, Page


class FieldSerializer(serializers.ModelSerializer):
    reference_page = serializers.SlugRelatedField(slug_field="slug", queryset=Page.objects.all(), required=False, allow_null=True)
    reference_page_title = serializers.CharField(source="reference_page.title", read_only=True, default=None)

    class Meta:
        model = Field
        fields = [
            "id", "key", "label", "type", "required", "help_text", "placeholder", "default", "options", "validators",
            "reference_page", "reference_page_title", "width", "show_in_list", "section", "position",
        ]
        read_only_fields = ["position"]

    def validate(self, data):
        page = self.context["page"] if self.instance is None else self.instance.page
        get = lambda name, fallback=None: data.get(name, getattr(self.instance, name, fallback) if self.instance else fallback)  # noqa: E731

        key = get("key")
        field_type = get("type")
        has_records = page.records.exists()

        # the key names the data in every record, the type decides how it was stored: both fixed once data exists
        if self.instance and has_records:
            if "key" in data and data["key"] != self.instance.key:
                raise serializers.ValidationError({"key": ["This page has records; the key can't change any more."]})
            if "type" in data and data["type"] != self.instance.type:
                raise serializers.ValidationError({"type": ["This page has records; the type can't change any more. Add a new field instead."]})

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
        if has_records and (self.instance is None or key != self.instance.key):
            stored_values = page.records.filter(data__has_key=key).values_list(f"data__{key}", flat=True)
            for stored in stored_values.iterator():
                try:
                    fieldtypes.clean_value(field_type, stored, options)
                except fieldtypes.FieldError as exc:
                    raise serializers.ValidationError(
                        {"key": [f"Older records still hold values under '{key}' that don't fit this type. Pick another key."]}
                    ) from exc

        reference = get("reference_page")
        if fieldtypes.TYPES[field_type].get("reference"):
            if reference is None:
                raise serializers.ValidationError({"reference_page": ["Pick the page this field links to."]})
        else:
            data["reference_page"] = None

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
        elif field_type == "reference":
            data["default"] = None
        return data


class PageSerializer(serializers.ModelSerializer):
    record_count = serializers.IntegerField(read_only=True, default=0)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Page
        fields = [
            "id", "slug", "title", "description", "module", "icon", "number_prefix", "title_field",
            "workflow_enabled", "is_published", "position", "created", "updated", "record_count", "permissions",
        ]
        read_only_fields = ["created", "updated"]

    def get_permissions(self, page):
        user = self.context["request"].user
        return {
            "can_create": user.has_role("member"),
            "can_manage_records": user.is_manager,
            "can_design": user.is_admin,
        }

    def validate_title_field(self, value):
        if value and (self.instance is None or not self.instance.fields.filter(key=value).exists()):
            raise serializers.ValidationError("Pick one of this page's fields.")
        return value

    def validate_slug(self, value):
        if self.instance and value != self.instance.slug and self.instance.records.exists():
            raise serializers.ValidationError("This page has records; its address can't change any more.")
        return value


class PageDetailSerializer(PageSerializer):
    """One page with its field definitions (`fields` can't be a declared attribute: DRF uses that name)."""

    def to_representation(self, page):
        data = super().to_representation(page)
        data["fields"] = FieldSerializer(page.fields.select_related("reference_page"), many=True).data
        return data
