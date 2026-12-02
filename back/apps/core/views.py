# GET /api/health/  -> {"status": "ok", "database": "ok"}  for uptime / load balancer health checks (no login)
# GET /api/meta/    -> app name + parts each app adds via api_meta() on its AppConfig
from django.apps import apps
from django.conf import settings
from django.db import connection
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def health(request):
    try:
        connection.ensure_connection()
        db = "ok"
    except Exception:  # any DB error means "down"; details stay in the server log
        db = "error"
    return Response({"status": "ok" if db == "ok" else "degraded", "database": db}, status=200 if db == "ok" else 503)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def meta(request):
    data = {"app_name": settings.APP_NAME}
    for config in apps.get_app_configs():
        if hasattr(config, "api_meta"):
            data[config.label] = config.api_meta()
    return Response(data)
