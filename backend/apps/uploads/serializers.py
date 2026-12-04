from rest_framework import serializers

from .models import ProcessingJob, SourceFile
from .services import NODE_STATE_GROUPS, pipeline_status, progress


class PersonSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    email = serializers.EmailField()


class LectureRefSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()


class ProcessingJobSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="get_stage_display")

    class Meta:
        model = ProcessingJob
        fields = ["stage", "label", "status", "error", "started_at", "finished_at", "progress_done", "progress_total"]


class NodeCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    processing = serializers.IntegerField()
    awaiting_review = serializers.IntegerField()
    flagged = serializers.IntegerField()
    failed = serializers.IntegerField()
    approved = serializers.IntegerField()
    exported = serializers.IntegerField()


class DocumentSerializer(serializers.ModelSerializer):
    """One uploaded file, as shown in the course documents list."""

    filename = serializers.CharField(source="original_name")
    class_id = serializers.UUIDField(source="klass_id", read_only=True)
    lecture = LectureRefSerializer()
    uploaded_by = serializers.SerializerMethodField()
    pipeline_status = serializers.SerializerMethodField()
    review = serializers.SerializerMethodField()

    class Meta:
        model = SourceFile
        fields = [
            "id", "class_id", "filename", "extension", "detected_type", "size_bytes", "lecture",
            "uploaded_by", "status", "pipeline_status", "review", "created_at", "updated_at",
        ]

    def get_uploaded_by(self, obj) -> PersonSerializer:
        u = obj.uploaded_by
        return {"id": u.id, "name": u.name or u.email, "email": u.email}

    def get_pipeline_status(self, obj) -> str:
        return pipeline_status(obj)

    def get_review(self, obj) -> NodeCountsSerializer:
        # Annotated by services.documents_for_class; computed directly otherwise.
        if hasattr(obj, "nodes_total"):
            return {key: getattr(obj, f"nodes_{key}") for key in NODE_STATE_GROUPS}
        from apps.review.models import Node

        nodes = Node.objects.filter(document__source_file=obj)
        counts = {"total": nodes.count()}
        for key, states in NODE_STATE_GROUPS.items():
            if states is not None:
                counts[key] = nodes.filter(state__in=states).count()
        return counts


class DocumentDetailSerializer(DocumentSerializer):
    """A document plus its pipeline stages and any error."""

    jobs = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()

    class Meta(DocumentSerializer.Meta):
        fields = DocumentSerializer.Meta.fields + ["error", "jobs", "progress"]

    def get_jobs(self, obj) -> ProcessingJobSerializer(many=True):
        jobs, _ = progress(obj)
        return ProcessingJobSerializer(jobs, many=True).data

    def get_progress(self, obj) -> int:
        _, percent = progress(obj)
        return percent


class AIProgressSerializer(serializers.Serializer):
    done = serializers.IntegerField()
    total = serializers.IntegerField()
    seconds_left = serializers.IntegerField(allow_null=True, help_text="Rough estimate; null until one is done.")


class DocumentStatusSerializer(serializers.Serializer):
    """Small payload for polling while a file is processed."""

    id = serializers.UUIDField()
    pipeline_status = serializers.CharField()
    progress = serializers.IntegerField(help_text="Percent done, 0-100, weighted by how long each stage takes.")
    done = serializers.BooleanField(help_text="True once nothing is left to wait for.")
    error = serializers.CharField(allow_blank=True)
    jobs = ProcessingJobSerializer(many=True)
    ai = AIProgressSerializer(allow_null=True, help_text="Pages or parts the AI has finished, while it runs.")


class AuditEventSerializer(serializers.Serializer):
    at = serializers.DateTimeField()
    type = serializers.CharField(
        help_text="uploaded, convert_succeeded / extract_failed / process_succeeded ..., ai_progress, ai_draft, "
        "edited, or a review action: approve, edit, flag, unflag, send_back, regenerate."
    )
    actor = PersonSerializer(allow_null=True)
    actor_type = serializers.ChoiceField(choices=["person", "ai", "system"])
    role = serializers.CharField(allow_null=True, help_text="Role in the class at the time, for review actions.")
    node_id = serializers.UUIDField(allow_null=True)
    version = serializers.IntegerField(allow_null=True)
    detail = serializers.CharField()
