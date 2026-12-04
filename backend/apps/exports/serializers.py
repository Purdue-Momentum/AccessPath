from rest_framework import serializers

from .models import Export


class ExportSerializer(serializers.ModelSerializer):
    lecture_title = serializers.CharField(source="lecture.title", read_only=True)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)
    # The uploaded file this export holds, or null when it holds the whole lecture.
    document = serializers.UUIDField(source="source_file_id", read_only=True, allow_null=True)

    class Meta:
        model = Export
        fields = ["id", "lecture", "document", "lecture_title", "status", "error", "check_report", "version_ids",
                  "created_by_email", "created_at", "updated_at"]
        read_only_fields = fields


class ExportCreateSerializer(serializers.Serializer):
    """POST body. Leave document_id out to export every file in the lecture."""

    document_id = serializers.UUIDField(required=False, allow_null=True)


class ExportListQuerySerializer(serializers.Serializer):
    """GET ?document=<id> lists only that file's exports."""

    document = serializers.UUIDField(required=False)


class DownloadSerializer(serializers.Serializer):
    url = serializers.URLField()