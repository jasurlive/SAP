from django.contrib import admin

from .models import Field, Page


class FieldInline(admin.TabularInline):
    model = Field
    fk_name = "page"
    extra = 0
    fields = ["position", "key", "label", "type", "required", "show_in_list", "validators", "options", "reference_page"]


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ["title", "slug", "module", "is_published", "workflow_enabled", "updated"]
    list_filter = ["module", "is_published", "workflow_enabled"]
    search_fields = ["title", "slug"]
    inlines = [FieldInline]
