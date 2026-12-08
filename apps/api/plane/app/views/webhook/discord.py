# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.serializers.discord_webhook import DiscordWebhookSerializer
from plane.bgtasks.discord_task import send_test_message
from plane.db.models import DiscordWebhook, Workspace

from ..base import BaseAPIView


class DiscordWebhookEndpoint(BaseAPIView):
    """Workspace settings → Discord notifications. Workspace admins only."""

    def _queryset(self, slug):
        return DiscordWebhook.objects.filter(workspace__slug=slug).prefetch_related("projects")

    def _serializer(self, slug, *args, **kwargs):
        workspace = Workspace.objects.get(slug=slug)
        return DiscordWebhookSerializer(*args, context={"workspace_id": workspace.id}, **kwargs)

    @allow_permission(allowed_roles=[ROLE.ADMIN], level="WORKSPACE")
    def get(self, request, slug, pk=None):
        if pk:
            hook = self._queryset(slug).filter(pk=pk).first()
            if not hook:
                return Response({"error": "Not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response(self._serializer(slug, hook).data)
        return Response(self._serializer(slug, self._queryset(slug), many=True).data)

    @allow_permission(allowed_roles=[ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug):
        serializer = self._serializer(slug, data=request.data)
        if serializer.is_valid():
            hook = serializer.save()
            return Response(self._serializer(slug, hook).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @allow_permission(allowed_roles=[ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug, pk):
        hook = self._queryset(slug).filter(pk=pk).first()
        if not hook:
            return Response({"error": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = self._serializer(slug, hook, data=request.data, partial=True)
        if serializer.is_valid():
            hook = serializer.save()
            return Response(self._serializer(slug, hook).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @allow_permission(allowed_roles=[ROLE.ADMIN], level="WORKSPACE")
    def delete(self, request, slug, pk):
        hook = self._queryset(slug).filter(pk=pk).first()
        if not hook:
            return Response({"error": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        hook.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DiscordWebhookTestEndpoint(BaseAPIView):
    """Send a test card to the channel now and report the outcome."""

    @allow_permission(allowed_roles=[ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug, pk):
        hook = DiscordWebhook.objects.filter(workspace__slug=slug, pk=pk).select_related("workspace").first()
        if not hook:
            return Response({"error": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        result = send_test_message(hook)
        hook.refresh_from_db()
        body = {
            "ok": result.ok,
            "error": result.error,
            "retry_after": result.retry_after if result.status_code == 429 else None,
            "last_delivery_at": hook.last_delivery_at,
            "last_delivery_status": hook.last_delivery_status,
            "last_delivery_error": hook.last_delivery_error,
        }
        return Response(body, status=status.HTTP_200_OK if result.ok else status.HTTP_502_BAD_GATEWAY)
