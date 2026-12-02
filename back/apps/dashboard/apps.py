# DASHBOARD: no models, reads the other apps and returns launchpad numbers (GET /api/dashboard/)
from django.apps import AppConfig


class DashboardConfig(AppConfig):
    name = "apps.dashboard"
