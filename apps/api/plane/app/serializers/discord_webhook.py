# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import serializers

from plane.db.models import DiscordWebhook, Project
from plane.license.utils.encryption import encrypt_data
from plane.utils.discord_webhook import (
    discord_webhook_fingerprint,
    mask_discord_webhook_url,
    validate_discord_webhook_url,
)

from .base import BaseSerializer

EVENT_FIELDS = (
    "on_work_item_created",
    "on_status_changed",
    "on_assignee_changed",
    "on_comment_created",
    "on_attachment_created",
    "on_page_created",
    "on_page_comment_created",
    "on_page_comment_resolved",
)


class DiscordWebhookSerializer(BaseSerializer):
    """Discord notification settings.

    `url` is write-only: it is a credential (anyone with it can post to the channel), so it is
    encrypted at rest and responses only carry `url_hint`. On update, leaving `url` out keeps
    the stored one. Validation errors never repeat the submitted URL.
    """

    url = serializers.CharField(write_only=True, required=False, max_length=512, trim_whitespace=True)
    projects = serializers.PrimaryKeyRelatedField(many=True, required=False, queryset=Project.objects.all())

    class Meta:
        model = DiscordWebhook
        fields = [
            "id",
            "name",
            "url",
            "url_hint",
            "is_active",
            "all_projects",
            "projects",
            *EVENT_FIELDS,
            "last_delivery_at",
            "last_delivery_status",
            "last_delivery_error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "url_hint",
            "last_delivery_at",
            "last_delivery_status",
            "last_delivery_error",
            "created_at",
            "updated_at",
        ]

    def _workspace_id(self):
        return self.context["workspace_id"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        return value

    def validate_url(self, value):
        try:
            url = validate_discord_webhook_url(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))
        duplicates = DiscordWebhook.objects.filter(
            workspace_id=self._workspace_id(), url_fingerprint=discord_webhook_fingerprint(url)
        )
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("This Discord webhook is already configured in this workspace.")
        return url

    def validate_projects(self, projects):
        outside = [p for p in projects if str(p.workspace_id) != str(self._workspace_id()) or p.deleted_at]
        if outside:
            # Same message as an unknown id: do not reveal projects of other workspaces.
            raise serializers.ValidationError("Select projects of this workspace.")
        return projects

    def validate(self, attrs):
        if not self.instance and not attrs.get("url"):
            raise serializers.ValidationError({"url": "The Discord webhook URL is required."})

        def current(name, default):
            if name in attrs:
                return attrs[name]
            return getattr(self.instance, name) if self.instance else default

        all_projects = current("all_projects", True)
        if "projects" in attrs:
            projects = attrs["projects"]
        else:
            projects = list(self.instance.projects.all()) if self.instance else []
        if not all_projects and not projects:
            raise serializers.ValidationError({"projects": "Select at least one project, or choose all projects."})
        if not any(current(name, True) for name in EVENT_FIELDS):
            raise serializers.ValidationError({"events": "Select at least one event."})
        return attrs

    def _apply_url(self, validated_data):
        url = validated_data.pop("url", None)
        if url:
            validated_data["url_encrypted"] = encrypt_data(url)
            validated_data["url_hint"] = mask_discord_webhook_url(url)
            validated_data["url_fingerprint"] = discord_webhook_fingerprint(url)
            # A new URL starts with a clean delivery record.
            validated_data["last_delivery_at"] = None
            validated_data["last_delivery_status"] = ""
            validated_data["last_delivery_error"] = ""
        return validated_data

    def create(self, validated_data):
        projects = validated_data.pop("projects", [])
        validated_data = self._apply_url(validated_data)
        if not validated_data.get("url_encrypted"):
            raise serializers.ValidationError({"url": "The URL could not be stored. Try again."})
        hook = DiscordWebhook.objects.create(workspace_id=self._workspace_id(), **validated_data)
        hook.projects.set(projects)
        return hook

    def update(self, instance, validated_data):
        projects = validated_data.pop("projects", None)
        validated_data = self._apply_url(validated_data)
        instance = super().update(instance, validated_data)
        if projects is not None:
            instance.projects.set(projects)
        return instance
