"""Uploads for "Files / photos" fields.

    POST /api/pages/<slug>/files/   multipart: file, field   -> {"id", "name", "size", "content_type"}
    GET  /api/files/<id>/                                     -> the file, if you may see its page

The type is decided from the extension (an allow-list) and checked against the file's first bytes; what the
browser claims is ignored. Images are shown inline, everything else is a download, and nothing is ever
served as HTML or SVG, so an upload can't run script in the app's origin.
"""

import hashlib
import mimetypes

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.builder import fieldtypes
from apps.builder.models import Page

from .models import Attachment

INLINE = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
SIGNATURES = {
    "png": [b"\x89PNG\r\n\x1a\n"], "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"], "gif": [b"GIF87a", b"GIF89a"],
    "webp": [b"RIFF"], "pdf": [b"%PDF"], "zip": [b"PK\x03\x04", b"PK\x05\x06"], "xlsx": [b"PK\x03\x04"], "docx": [b"PK\x03\x04"],
    "ods": [b"PK\x03\x04"], "odt": [b"PK\x03\x04"], "xls": [b"\xd0\xcf\x11\xe0"], "doc": [b"\xd0\xcf\x11\xe0"],
}


def _visible_page(user, slug):
    qs = Page.objects.all() if user.is_admin else Page.objects.filter(is_published=True)
    return get_object_or_404(qs, slug=slug)


class FileUploadView(APIView):
    def post(self, request, page_slug):
        page = _visible_page(request.user, page_slug)
        if not request.user.has_role("member"):
            raise PermissionDenied("Viewers can't upload files.")
        field = page.fields.filter(key=request.data.get("field"), type="file").first()
        if field is None:
            raise ValidationError({"field": ["This page has no such file field."]})
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})

        name = upload.name.replace("\\", "/").rsplit("/", 1)[-1][:200] or "file"
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        allowed = field.validators.get("allowed_extensions") or fieldtypes.DEFAULT_EXTENSIONS
        if ext not in allowed or ext in fieldtypes.FORBIDDEN_EXTENSIONS:
            raise ValidationError({"file": [f"Allowed file types: {', '.join(allowed)}."]})
        limit_mb = min(field.validators.get("max_size_mb") or settings.FILE_MAX_MB, settings.FILE_MAX_MB)
        if upload.size > limit_mb * 1024 * 1024:
            raise ValidationError({"file": [f"The file is larger than {limit_mb} MB."]})
        head = upload.read(16)
        upload.seek(0)
        if ext in SIGNATURES and not any(head.startswith(sig) for sig in SIGNATURES[ext]):
            raise ValidationError({"file": [f"The file's content doesn't look like a .{ext} file."]})
        if ext in ("txt", "csv") and b"\x00" in head:
            raise ValidationError({"file": ["The file doesn't look like text."]})

        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)
        content_type = INLINE.get(ext) or mimetypes.types_map.get(f".{ext}", "application/octet-stream")
        attachment = Attachment(
            page=page, field_key=field.key, name=name, size=upload.size, content_type=content_type,
            sha256=digest.hexdigest(), uploaded_by=request.user,
        )
        attachment.file.save(f"{attachment.pk}.{ext}", upload, save=False)
        attachment.save()
        return Response(attachment.info(), status=status.HTTP_201_CREATED)


class FileDownloadView(APIView):
    def get(self, request, pk):
        attachment = Attachment.objects.select_related("page").filter(pk=pk).first()
        if attachment is None or (not attachment.page.is_published and not request.user.is_admin):
            raise Http404  # same answer whether it exists or not
        if attachment.record_id is None and attachment.uploaded_by_id != request.user.pk:
            raise Http404  # an upload not saved into a record yet belongs to its uploader
        ext = attachment.name.rsplit(".", 1)[-1].lower()
        inline = ext in INLINE and request.query_params.get("download") != "1"
        try:
            handle = attachment.file.open("rb")
        except FileNotFoundError as exc:
            raise Http404 from exc
        response = FileResponse(handle, as_attachment=not inline, filename=attachment.name, content_type=attachment.content_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
        response["Cache-Control"] = "private, max-age=3600"
        return response
