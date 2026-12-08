# RECORDS: what people enter into the pages designed in apps.builder.
#   models.py     Record (values as validated JSON, number, status, version), AuditEvent (history)
#   services.py   create / update / transition / delete: validation, locking, numbering, audit
#   views.py      the API under /api/pages/<slug>/records/
from django.apps import AppConfig


class RecordsConfig(AppConfig):
    name = "apps.records"

    def api_meta(self):
        from .serializers import ACTIONS

        return {"actions": ACTIONS}
