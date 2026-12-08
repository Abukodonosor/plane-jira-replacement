# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Third party imports
from rest_framework import serializers

# Module imports
from plane.db.models import PageComment, PageCommentEdit
from plane.utils.content_validator import validate_html_content
from plane.utils.html_processor import strip_tags

from .base import BaseSerializer

# The quoted text is shown next to the thread; it does not need to hold a whole section.
MAX_ANCHOR_TEXT_LENGTH = 1000


def clean_comment_html(value):
    """Sanitise comment HTML and reject a comment with no text."""
    if not isinstance(value, str):
        raise serializers.ValidationError("Not a valid string.")
    is_valid, error_message, sanitized_html = validate_html_content(value)
    if not is_valid:
        raise serializers.ValidationError(error_message)
    html = sanitized_html if sanitized_html is not None else value
    if not strip_tags(html).strip():
        raise serializers.ValidationError("A comment cannot be empty.")
    return html


class PageCommentSerializer(BaseSerializer):
    is_removed = serializers.SerializerMethodField()
    edit_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = PageComment
        fields = [
            "id",
            "page",
            "parent",
            "actor",
            "comment_html",
            "comment_json",
            "edited_at",
            "edit_count",
            "is_removed",
            "resolved_at",
            "resolved_by",
            "anchor_id",
            "anchor_text",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_is_removed(self, obj):
        return obj.removed_at is not None


class PageCommentCreateSerializer(serializers.Serializer):
    comment_html = serializers.CharField(trim_whitespace=False)
    comment_json = serializers.JSONField(required=False, default=dict)
    parent = serializers.UUIDField(required=False, allow_null=True, default=None)
    anchor_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    anchor_text = serializers.CharField(required=False, allow_blank=True, default="", trim_whitespace=False)

    def validate_comment_html(self, value):
        return clean_comment_html(value)

    def validate_comment_json(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Not a valid object.")
        return value

    def validate_anchor_text(self, value):
        return value[:MAX_ANCHOR_TEXT_LENGTH]

    def validate(self, attrs):
        if attrs.get("parent") and attrs.get("anchor_id"):
            raise serializers.ValidationError({"anchor_id": "A reply cannot be anchored to text."})
        if not attrs.get("anchor_id"):
            attrs["anchor_text"] = ""
        return attrs


class PageCommentUpdateSerializer(serializers.Serializer):
    comment_html = serializers.CharField(trim_whitespace=False)
    comment_json = serializers.JSONField(required=False, default=dict)

    def validate_comment_html(self, value):
        return clean_comment_html(value)

    def validate_comment_json(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Not a valid object.")
        return value


class PageCommentEditSerializer(BaseSerializer):
    class Meta:
        model = PageCommentEdit
        fields = ["id", "comment", "comment_html", "comment_json", "created_by", "created_at"]
        read_only_fields = fields
