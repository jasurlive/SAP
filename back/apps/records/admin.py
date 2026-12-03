from django.contrib import admin

from .models import AuditEvent, Record


@admin.register(Record)
class RecordAdmin(admin.ModelAdmin):
    # data is validated by apps.records.services; edit records in the app, not here
    list_display = ["__str__", "page", "status", "created_by", "updated"]
    list_filter = ["page", "status"]
    search_fields = ["title", "search_text"]
    readonly_fields = ["page", "number", "number_text", "data", "title", "search_text", "status", "version", "created_by", "updated_by", "created", "updated"]

    def has_add_permission(self, request):
        return False


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["created", "page", "record_number", "action", "actor"]
    list_filter = ["page", "action"]
    readonly_fields = [f.name for f in AuditEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
