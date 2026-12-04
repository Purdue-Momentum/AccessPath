from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.classes.models import Lecture
from apps.classes.permissions import IsClassMember
from apps.storage import s3
from apps.uploads.models import SourceFile

from . import services
from .models import Export
from .rendering import ExportError
from .serializers import DownloadSerializer, ExportCreateSerializer, ExportListQuerySerializer, ExportSerializer


class LectureExportListCreate(APIView):
    """GET this lecture's exports, newest first. POST starts a new export of the lecture."""

    permission_classes = [IsAuthenticated, IsClassMember]  # IsAuthenticated first, or logged out is a 500

    def _lecture(self, class_id, lecture_id):
        return get_object_or_404(Lecture, id=lecture_id, klass_id=class_id)

    @extend_schema(parameters=[ExportListQuerySerializer], responses=ExportSerializer(many=True))
    def get(self, request, class_id, lecture_id):
        lecture = self._lecture(class_id, lecture_id)
        query = ExportListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        exports = Export.objects.filter(lecture=lecture).select_related("lecture", "created_by")
        if query.validated_data.get("document"):
            exports = exports.filter(source_file_id=query.validated_data["document"])
        return Response(ExportSerializer(exports, many=True).data)

    @extend_schema(request=ExportCreateSerializer, responses={202: ExportSerializer, 409: None})
    def post(self, request, class_id, lecture_id):
        lecture = self._lecture(class_id, lecture_id)
        body = ExportCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        document_id = body.validated_data.get("document_id")
        # Only a file that belongs to this lecture: anything else is "not found".
        source_file = get_object_or_404(SourceFile, id=document_id, lecture=lecture) if document_id else None
        try:
            export = services.start_export(lecture=lecture, user=request.user, source_file=source_file)
        except ExportError as e:
            return Response({"detail": str(e)}, status=status.HTTP_409_CONFLICT)
        return Response(ExportSerializer(export).data, status=status.HTTP_202_ACCEPTED)


class ExportDetail(APIView):
    """GET one export. The frontend polls this until status is done or failed."""

    permission_classes = [IsAuthenticated, IsClassMember]  # IsAuthenticated first, or logged out is a 500

    @extend_schema(responses=ExportSerializer)
    def get(self, request, class_id, export_id):
        export = get_object_or_404(Export.objects.select_related("lecture", "created_by"),
                                   id=export_id, klass_id=class_id)
        return Response(ExportSerializer(export).data)


class ExportDownload(APIView):
    """GET a short lived link to the finished HTML file."""

    permission_classes = [IsAuthenticated, IsClassMember]  # IsAuthenticated first, or logged out is a 500

    @extend_schema(responses={200: DownloadSerializer, 409: None})
    def get(self, request, class_id, export_id):
        export = get_object_or_404(Export.objects.select_related("lecture"), id=export_id, klass_id=class_id)
        if export.status != Export.Status.DONE:
            return Response({"detail": "This export is not finished."}, status=status.HTTP_409_CONFLICT)
        filename = f"{slugify(export.lecture.title) or 'lecture'}.html"
        return Response({"url": s3.presign_download(export.html_s3_key, filename=filename)})

class ExportFile(APIView):
    """
    GET the finished accessible HTML itself. ?download=1 saves it instead of opening it.

    Served through Django rather than a presigned S3 link, so it also works with the
    local MinIO, whose address is only reachable inside Docker.
    """

    permission_classes = [IsAuthenticated, IsClassMember]

    @extend_schema(
        parameters=[OpenApiParameter(name="download", type=OpenApiTypes.BOOL, required=False)],
        responses={(200, "text/html"): OpenApiTypes.STR, 409: None},
    )
    def get(self, request, class_id, export_id):
        export = get_object_or_404(Export.objects.select_related("lecture"), id=export_id, klass_id=class_id)
        if export.status != Export.Status.DONE:
            return Response({"detail": "This export is not finished."}, status=status.HTTP_409_CONFLICT)
        filename = f"{slugify(export.lecture.title) or 'lecture'}.html"
        try:
            html = s3.get_bytes(export.html_s3_key)
        except s3.MissingObject:
            return Response({"detail": "The exported file is missing from storage."}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(html, content_type="text/html; charset=utf-8")
        disposition = "attachment" if request.query_params.get("download") in ("1", "true") else "inline"
        response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
        response["X-Content-Type-Options"] = "nosniff"
        # Previewed in an <iframe> on our own pages; still refuses framing by other sites.
        response["X-Frame-Options"] = "SAMEORIGIN"
        # The export is our own generated HTML, but keep it from running scripts if opened directly.
        # Our own generated HTML, but it contains text from uploads: no scripts, no plugins,
        # and `sandbox` as a second lock (PIPELINE_REWORK.md item S1).
        response["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
            "frame-ancestors 'self'; sandbox"
        )
        return response
