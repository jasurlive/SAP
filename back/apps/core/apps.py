# CORE: shared building blocks for every other app.
#   models.py       TimeStampedModel (created/updated on every model)
#   pagination.py   DefaultPagination ({count, next, previous, results})
#   exceptions.py   one error shape for the whole API
#   views.py        GET /api/health/ (uptime probes), GET /api/meta/ (app name, roles, limits)
from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
