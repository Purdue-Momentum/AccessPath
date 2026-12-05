from rest_framework import serializers

from .models import Comment, Node, NodeVersion, ReviewAction


class NodeVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = NodeVersion
        fields = [
            "id",
            "node",
            "number",
            "content",
            "extra",
            "author_type",
            "author",
            "model",
            "prompt_version",
            "note",
            "created_at",
        ]
        read_only_fields = ["id", "node", "number", "author", "created_at"]


class CommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = ["id", "node", "version", "author", "text", "resolved", "created_at"]
        read_only_fields = ["id", "node", "author", "created_at"]


class ReviewActionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReviewAction
        fields = [
            "id",
            "node",
            "version",
            "actor",
            "role",
            "action",
            "comment",
            "from_state",
            "to_state",
            "created_at",
        ]
        read_only_fields = fields


class NodeSerializer(serializers.ModelSerializer):
    current_version = NodeVersionSerializer(read_only=True)
    source_file = serializers.UUIDField(source="document.source_file_id", read_only=True,
                                        help_text="The uploaded file (documents/{id}) this node came from.")

    class Meta:
        model = Node
        fields = [
            "id",
            "klass",
            "lecture",
            "document",
            "source_file",
            "order",
            "kind",
            "state",
            "confidence",
            "assignee",
            "current_version",
            "flag_reason",
            "source_ref",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class NodeDetailSerializer(serializers.ModelSerializer):
    current_version = NodeVersionSerializer(read_only=True)
    versions = NodeVersionSerializer(many=True, read_only=True)
    comments = CommentSerializer(many=True, read_only=True)
    actions = ReviewActionSerializer(many=True, read_only=True)

    class Meta:
        model = Node
        fields = [
            "id",
            "klass",
            "lecture",
            "document",
            "order",
            "kind",
            "state",
            "confidence",
            "assignee",
            "current_version",
            "flag_reason",
            "source_ref",
            "versions",
            "comments",
            "actions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ActionInputSerializer(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class BulkApproveInputSerializer(serializers.Serializer):
    node_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=True,
        help_text="Optional list of node UUIDs to approve. If omitted/empty, approves all eligible nodes in the class.",
    )
    lecture = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Optional lecture UUID to scope Approve All to a single lecture.",
    )
    source_file = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Optional source_file UUID to scope Approve All to a single uploaded file.",
    )


class VersionCreateInputSerializer(serializers.Serializer):
    content = serializers.CharField()
    long_description = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Longer image/graph description saved into extra.long_description.",
    )
    extra = serializers.JSONField(required=False, default=dict)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class KindChangeInputSerializer(serializers.Serializer):
    # An unknown kind is rejected here (400) by the ChoiceField before any per-kind
    # field validation runs in apps/review/kind_change.py.
    kind = serializers.ChoiceField(choices=Node.Kind.choices)
    content = serializers.CharField()
    extra = serializers.JSONField(required=False, default=dict)
    note = serializers.CharField(required=False, allow_blank=True, default="")
