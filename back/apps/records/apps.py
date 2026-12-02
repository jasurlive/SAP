# RECORDS: what people enter into the pages designed in apps.builder.
#   models.py     Record (values as validated JSON, number, status, version), AuditEvent (history)
#   services.py   create / update / transition / delete: validation, locking, numbering, audit
#   views.py      the API under /api/pages/<slug>/records/
#   management/commands/seed_demo.py   demo pages (customers, products, sales orders) to try it out
from django.apps import AppConfig


class RecordsConfig(AppConfig):
    name = "apps.records"

    def api_meta(self):
        from .serializers import ACTIONS, STATUSES

        return {"statuses": STATUSES, "actions": ACTIONS}
