# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import serializers

from plane.app.permissions import ROLE
from plane.db.models import Initiative, User, WorkspaceMember

from .base import BaseSerializer

# Workspace roles that may lead an initiative: guests cannot see initiatives at all.
LEAD_ROLES = (ROLE.ADMIN.value, ROLE.MEMBER.value)


class InitiativeSerializer(BaseSerializer):
    """Initiative fields. Linked projects, epics and progress are added by the views, which
    know what the requesting user may see."""

    lead_id = serializers.PrimaryKeyRelatedField(
        source="lead", queryset=User.objects.all(), allow_null=True, required=False
    )

    class Meta:
        model = Initiative
        fields = [
            "id",
            "name",
            "description",
            "lead_id",
            "start_date",
            "target_date",
            "status",
            "workspace",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "workspace", "created_by", "updated_by", "created_at", "updated_at"]

    def validate_name(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        return value

    def validate_lead_id(self, lead):
        if lead is None:
            return lead
        is_member = WorkspaceMember.objects.filter(
            workspace_id=self.context["workspace_id"], member=lead, is_active=True, role__in=LEAD_ROLES
        ).exists()
        if not is_member:
            # Same message for unknown users and outsiders: do not reveal who exists elsewhere.
            raise serializers.ValidationError("Select a member of this workspace.")
        return lead

    def validate(self, attrs):
        def current(name):
            if name in attrs:
                return attrs[name]
            return getattr(self.instance, name, None)

        start_date, target_date = current("start_date"), current("target_date")
        if start_date and target_date and start_date > target_date:
            raise serializers.ValidationError({"target_date": "Target date must be on or after the start date."})
        return attrs
