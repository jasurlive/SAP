# every error leaves the API in DRF's shape: {"detail": "..."} or {"field": ["msg"]}
# unexpected exceptions are logged with a traceback and answered with a plain 500 (no internals leak)
import logging

from django.db import IntegrityError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("apps")


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is not None:
        return response
    if isinstance(exc, IntegrityError):
        logger.warning("Integrity error in %s: %s", context.get("view"), exc)
        return Response({"detail": "This change conflicts with existing data."}, status=status.HTTP_409_CONFLICT)
    logger.exception("Unhandled error in %s", context.get("view"))
    return Response({"detail": "Server error. It has been logged."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
