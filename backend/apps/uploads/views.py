import hashlib
import os
import uuid

import magic
from celery import chord
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field, inline_serializer
from rest_framework import serializers, status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.classes.models import Class, Lecture
from apps.classes.permissions import IsClassMember
from apps.pipeline.tasks import process_document
from apps.storage.s3 import class_key, put_bytes

from .models import ParsedDocument, ProcessingJob, SourceFile
from .tasks import convert_source_file, extract_source_file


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