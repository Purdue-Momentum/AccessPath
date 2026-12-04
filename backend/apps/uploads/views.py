import hashlib
import os
import urllib.parse
import uuid

import magic
from celery import chord
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.classes.models import Class, Lecture
from apps.classes.permissions import IsClassMember
from apps.pipeline.tasks import process_document
from apps.storage.s3 import MissingObject, class_key, get_bytes, put_fileobj

from .models import ParsedDocument, ProcessingJob, SourceFile
from .serializers import (
    AuditEventSerializer,
    DocumentDetailSerializer,
    DocumentSerializer,
    DocumentStatusSerializer,
)
from .services import ai_progress, audit_events, documents_for_class, get_document_for, pipeline_status, progress
from .tasks import convert_source_file, extract_source_file

# Originals that may open in the browser. Everything else is forced to download.
INLINE_SAFE_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}
# No scripts, plugins or framing by other sites. `sandbox` also disables scripts in anything
# that slips through; PDFs skip it because Chrome's built-in PDF viewer won't open in a sandbox.
_BASE_CSP = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; frame-ancestors 'self'"
PDF_CSP = f"{_BASE_CSP}; object-src 'self'"
SANDBOX_CSP = f"{_BASE_CSP}; sandbox"


# What can be uploaded: extension -> types the file's bytes may sniff as. Word and PowerPoint
# are zip files; some generators produce ones libmagic only recognises as plain zip.
ALLOWED_UPLOADS = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
    ".pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/zip"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".gif": {"image/gif"},
    ".webp": {"image/webp"},
}
SNIFF_BYTES = 8192  # libmagic identifies all of the above from the start of the file


def sniff_type(f):
    """The file's real type, from its first bytes (not its name)."""
    f.seek(0)
    head = f.read(SNIFF_BYTES)
    f.seek(0)
    return magic.from_buffer(head, mime=True)


def check_upload(f):
    """None if the file may be uploaded, else (message, HTTP status). PIPELINE_REWORK.md item S2."""
    extension = os.path.splitext(f.name)[1].lower()
    if extension not in ALLOWED_UPLOADS:
        return (f"{f.name}: {extension or 'this'} files aren't supported. "
                "Upload a PDF, Word (.docx), PowerPoint (.pptx) or image.", status.HTTP_400_BAD_REQUEST)
    if not f.size:
        return f"{f.name} is empty.", status.HTTP_400_BAD_REQUEST
    if f.size > settings.MAX_UPLOAD_BYTES:
        limit = settings.MAX_UPLOAD_BYTES // (1024 * 1024)
        return f"{f.name} is larger than {limit} MB.", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    detected = sniff_type(f)
    if detected not in ALLOWED_UPLOADS[extension]:
        return (f"{f.name} doesn't look like a real {extension} file (it looks like {detected}).",
                status.HTTP_400_BAD_REQUEST)
    return None


def sha256_of(f):
    """Hash in chunks so large files aren't held in memory."""
    f.seek(0)
    digest = hashlib.sha256()
    for chunk in f.chunks():
        digest.update(chunk)
    return digest.hexdigest()


@extend_schema_field(OpenApiTypes.BINARY)
class _UploadedFileField(serializers.FileField):
    """Documents each upload as a binary file (a file picker in /api/docs/)."""


class UploadFiles(APIView):
    # Only active, logged-in members of the class in the URL may upload into it.
    permission_classes = [IsClassMember]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={
            "multipart/form-data": inline_serializer(
                name="UploadFilesRequest",
                fields={
                    "lecture_id": serializers.UUIDField(),
                    "files": serializers.ListField(child=_UploadedFileField()),
                },
            )
        },
        responses={
            201: inline_serializer(
                name="UploadFilesResponse",
                fields={
                    "results": inline_serializer(
                        name="UploadedFile",
                        many=True,
                        fields={
                            "id": serializers.UUIDField(),
                            "filename": serializers.CharField(),
                            "s3_key": serializers.CharField(),
                        },
                    )
                },
            )
        },
    )
    def post(self, request, class_id):

        klass = get_object_or_404(Class, id=class_id)

        lecture_id = request.POST.get("lecture_id")
        if not lecture_id:
            return Response(
                {"error": "No lecture id provided."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # The lecture must belong to this class, so a member of one class
        # cannot attach files to another class's lecture.
        try:
            lecture = get_object_or_404(Lecture.objects.filter(klass=klass), id=lecture_id)
        except ValidationError:
            return Response(
                {"error": "Invalid lecture id."},
                status=status.HTTP_400_BAD_REQUEST
            )

        files = request.FILES.getlist('files')

        if not files:
            return Response(
                {"error": "No files provided."},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check every file before saving any, so one bad file can't leave the others
        # half-saved (PIPELINE_REWORK.md item S2).
        checked = []
        for f in files:
            problem = check_upload(f)
            if problem:
                message, code = problem
                return Response({"error": message}, status=code)
            checked.append((f, os.path.splitext(f.name)[1].lower(), sniff_type(f)))

        results = []

        with transaction.atomic():
            for f, extension, detected_type in checked:
                original_name = f.name
                size_bytes = f.size
                sha256_hash = sha256_of(f)

                # Stream to S3 in parts instead of reading the whole file into memory.
                file_uuid = uuid.uuid4()
                s3_key = class_key(class_id, "uploads", str(file_uuid), original_name)
                f.seek(0)
                put_fileobj(s3_key, f, detected_type)

                source_file = SourceFile(
                    klass=klass,
                    lecture=lecture,
                    uploaded_by=request.user,
                    original_name=original_name,
                    extension=extension,
                    detected_type=detected_type,
                    size_bytes=size_bytes,
                    sha256=sha256_hash,
                    s3_key=s3_key,
                    status=SourceFile.Status.UPLOADED
                )
                source_file.save()

                results.append({
                    "id": source_file.id,
                    "filename": source_file.original_name,
                    "s3_key": source_file.s3_key
                })

                ProcessingJob.objects.create(
                    source_file=source_file,
                    stage=ProcessingJob.Stage.CONVERT,
                    status=ProcessingJob.Status.QUEUED
                )

                ProcessingJob.objects.create(
                    source_file=source_file,
                    stage=ProcessingJob.Stage.EXTRACT,
                    status=ProcessingJob.Status.QUEUED
                )

                parsed_document = ParsedDocument.objects.create(
                    source_file=source_file
                )

                # Parameter necessary because source_file.id
                # will be passed by reference and python
                # doesn't have block scoping for for loops
                def dispatch(sf_id=source_file.id, pd_id=parsed_document.id):
                    chord([
                        convert_source_file.s(sf_id),
                        extract_source_file.s(sf_id)
                    ])(process_document.si(pd_id))

                transaction.on_commit(dispatch)

        return Response({"results": results}, status=status.HTTP_201_CREATED)

class DocumentList(generics.ListAPIView):
    """GET every uploaded file in a class, newest first. Members only."""

    serializer_class = DocumentSerializer
    permission_classes = [IsClassMember]

    @extend_schema(
        parameters=[OpenApiParameter(name="lecture", type=OpenApiTypes.UUID, required=False,
                                     description="Only files uploaded to this lecture.")]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = documents_for_class(self.kwargs["class_id"])
        lecture = self.request.query_params.get("lecture")
        if lecture:
            try:
                qs = qs.filter(lecture_id=uuid.UUID(lecture))
            except ValueError:
                raise DRFValidationError({"lecture": "Not a valid id."}) from None
        return qs


class DocumentDetail(APIView):
    """GET one uploaded file with its pipeline stages and review counts."""

    @extend_schema(responses=DocumentDetailSerializer)
    def get(self, request, document_id):
        source_file = get_document_for(request.user, document_id)
        return Response(DocumentDetailSerializer(source_file).data)


class DocumentStatus(APIView):
    """GET a small progress payload, meant to be polled while the file is processed."""

    @extend_schema(responses=DocumentStatusSerializer)
    def get(self, request, document_id):
        source_file = get_document_for(request.user, document_id)
        jobs, percent = progress(source_file)
        state = pipeline_status(source_file)
        failed_job = next((j for j in jobs if j.status == ProcessingJob.Status.FAILED), None)
        return Response(DocumentStatusSerializer({
            "id": source_file.id,
            "pipeline_status": state,
            "progress": percent,
            "done": state != "processing",
            "error": source_file.error or (failed_job.error if failed_job else ""),
            "jobs": jobs,
            "ai": ai_progress(jobs),
        }).data)


class DocumentAudit(APIView):
    """GET the audit timeline for one file: upload, pipeline, AI drafts, edits, review actions."""

    @extend_schema(responses=AuditEventSerializer(many=True))
    def get(self, request, document_id):
        source_file = get_document_for(request.user, document_id)
        return Response(AuditEventSerializer(audit_events(source_file), many=True).data)


class DocumentOriginal(APIView):
    """
    GET the original uploaded file, unchanged. Members of its class only.

    Served through Django (not a presigned S3 link) so it works with the local MinIO,
    whose address is only reachable inside Docker. ?download=1 saves instead of opening.
    """

    @extend_schema(
        parameters=[OpenApiParameter(name="download", type=OpenApiTypes.BOOL, required=False)],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    def get(self, request, document_id):
        source_file = get_document_for(request.user, document_id)
        try:
            data = get_bytes(source_file.s3_key)
        except MissingObject:
            return Response({"detail": "The original file is missing from storage."}, status=status.HTTP_404_NOT_FOUND)
        # Only types a browser shows without running anything are served inline. Anything else
        # (HTML, SVG, XML, Office files, ...) is sent as an opaque download, so an uploaded page
        # can never run script on the app's own origin (stored XSS; PIPELINE_REWORK.md item S1).
        detected = source_file.detected_type or ""
        safe = detected in INLINE_SAFE_TYPES
        wants_download = request.query_params.get("download") in ("1", "true")
        response = HttpResponse(data, content_type=detected if safe else "application/octet-stream")
        disposition = "inline" if safe and not wants_download else "attachment"
        quoted = urllib.parse.quote(source_file.original_name)
        response["Content-Disposition"] = f"{disposition}; filename*=UTF-8''{quoted}"
        response["X-Content-Type-Options"] = "nosniff"
        # Previewed in an <iframe> on our own pages; still refuses framing by other sites.
        response["X-Frame-Options"] = "SAMEORIGIN"
        response["Content-Security-Policy"] = PDF_CSP if detected == "application/pdf" else SANDBOX_CSP
        return response


class DocumentPageImage(APIView):
    """
    GET the picture of one page of the original (rendered at upload, PIPELINE_REWORK.md R1), so
    reviewers can see the slide next to the pieces drafted from it. Members of its class only.
    """

    @extend_schema(responses={(200, "image/png"): OpenApiTypes.BINARY})
    def get(self, request, document_id, page):
        source_file = get_document_for(request.user, document_id)
        assets = getattr(getattr(source_file, "parsed", None), "assets", None) or []
        key = next((a.get("key") for a in assets if a.get("kind") == "page" and a.get("page") == page), None)
        if not key:
            return Response({"detail": "This document has no picture of that page."}, status=status.HTTP_404_NOT_FOUND)
        try:
            data = get_bytes(key)
        except MissingObject:
            return Response({"detail": "The page picture is missing from storage."}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(data, content_type="image/png")
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = SANDBOX_CSP
        response["Cache-Control"] = "private, max-age=3600"  # pages never change once rendered
        return response
