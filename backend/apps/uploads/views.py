import hashlib
import os
import urllib.parse
import uuid

import magic
from celery import chord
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
from apps.storage.s3 import MissingObject, class_key, get_bytes, put_bytes

from .models import ParsedDocument, ProcessingJob, SourceFile
from .serializers import (
    AuditEventSerializer,
    DocumentDetailSerializer,
    DocumentSerializer,
    DocumentStatusSerializer,
)
from .services import audit_events, documents_for_class, get_document_for, pipeline_status, progress
from .tasks import convert_source_file, extract_source_file

# Originals that may open in the browser. Everything else is forced to download.
INLINE_SAFE_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}
# No scripts, plugins or framing by other sites. `sandbox` also disables scripts in anything
# that slips through; PDFs skip it because Chrome's built-in PDF viewer won't open in a sandbox.
_BASE_CSP = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; frame-ancestors 'self'"
PDF_CSP = f"{_BASE_CSP}; object-src 'self'"
SANDBOX_CSP = f"{_BASE_CSP}; sandbox"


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
        
        results = []

        for f in files:
            original_name = f.name
            extension = os.path.splitext(original_name)[1]
            size_bytes = f.size
            
            # Inefficient: Struggles with large files
            file_data = f.read()
            sha256_hash = hashlib.sha256(file_data).hexdigest()
            detected_type = magic.from_buffer(file_data, mime=True)

            # Uploading to s3
            file_uuid = uuid.uuid4()
            s3_key = class_key(class_id, "uploads", str(file_uuid), original_name)
            put_bytes(s3_key, file_data, detected_type)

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
