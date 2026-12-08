# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import uuid

# Django imports
from django.conf import settings
from django.http import HttpResponseRedirect
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.bgtasks.storage_metadata_task import get_asset_object_metadata
from plane.db.models import FileAsset, Page, ProjectMember
from plane.settings.storage import S3Storage
from plane.throttles.asset import AssetRateThrottle
from plane.utils.file_types import declared_content_type, file_too_large_message, storage_content_type
from plane.utils.path_validator import sanitize_filename

from ..base import BaseAPIView

ADMIN, MEMBER, GUEST = 20, 15, 5


def _serialize(asset):
    return {
        "id": str(asset.id),
        "name": asset.attributes.get("name"),
        "type": asset.attributes.get("type"),
        "size": asset.size,
        "created_at": asset.created_at,
        "created_by": str(asset.created_by_id),
    }


def _error(message, code):
    return Response({"error": message}, status=code)


class PageAttachmentEndpoint(BaseAPIView):
    """Files attached to a page. Reading follows who can see the page, writing who can edit it."""

    def get_throttles(self):
        return [AssetRateThrottle()] if self.request.method == "POST" else super().get_throttles()

    def _page(self, request, slug, project_id, page_id, write=False):
        """Return (page, None) when allowed, else (None, error response)."""
        member = (
            ProjectMember.objects.filter(
                member=request.user,
                workspace__slug=slug,
                project_id=project_id,
                is_active=True,
                project__archived_at__isnull=True,
            )
            .select_related("project")
            .first()
        )
        page = (
            Page.objects.filter(
                pk=page_id,
                workspace__slug=slug,
                project_pages__project_id=project_id,
                project_pages__deleted_at__isnull=True,
            ).first()
            if member
            else None
        )
        is_owner = page is not None and page.owned_by_id == request.user.id
        hidden = (
            page is None
            or (not is_owner and page.access == Page.PRIVATE_ACCESS)
            or (not is_owner and member.role == GUEST and not member.project.guest_view_all_features)
        )
        # the same answer as for a missing page, so a private one is not revealed
        if hidden:
            return None, _error("Page not found", status.HTTP_404_NOT_FOUND)
        if write:
            if page.access == Page.PUBLIC_ACCESS and member.role not in (ADMIN, MEMBER):
                return None, _error("You don't have the required permissions.", status.HTTP_403_FORBIDDEN)
            if page.is_locked or page.archived_at:
                return None, _error("The page is locked or archived", status.HTTP_400_BAD_REQUEST)
        return page, None

    def _attachment(self, page, project_id, pk):
        return FileAsset.objects.filter(
            pk=pk, page=page, project_id=project_id, entity_type=FileAsset.PAGE_ATTACHMENT, is_deleted=False
        ).first()

    def get(self, request, slug, project_id, page_id, pk=None):
        page, error = self._page(request, slug, project_id, page_id)
        if error:
            return error
        if pk is None:
            assets = FileAsset.objects.filter(
                page=page,
                project_id=project_id,
                entity_type=FileAsset.PAGE_ATTACHMENT,
                is_uploaded=True,
                is_deleted=False,
            ).order_by("-created_at")
            return Response([_serialize(asset) for asset in assets], status=status.HTTP_200_OK)

        asset = self._attachment(page, project_id, pk)
        if asset is None or not asset.is_uploaded:
            return _error("Attachment not found", status.HTTP_404_NOT_FOUND)
        # always a download, never rendered in the browser
        url = S3Storage(request=request).generate_presigned_url(
            object_name=asset.asset.name, disposition="attachment", filename=asset.attributes.get("name")
        )
        return HttpResponseRedirect(url)

    def post(self, request, slug, project_id, page_id):
        page, error = self._page(request, slug, project_id, page_id, write=True)
        if error:
            return error
        name = sanitize_filename(request.data.get("name")) or "unnamed"
        # Any file type: the reported type is only a label; storage and downloads use a safe
        # type (plane.utils.file_types), so nothing uploaded here is ever rendered.
        file_type = declared_content_type(request.data.get("type"))
        try:
            size = int(request.data.get("size") or 0)
        except (TypeError, ValueError, OverflowError):
            size = 0
        if size <= 0:
            return _error("The file is empty.", status.HTTP_400_BAD_REQUEST)
        if size > settings.FILE_SIZE_LIMIT:
            return _error(file_too_large_message(), status.HTTP_400_BAD_REQUEST)

        key = f"{page.workspace_id}/{uuid.uuid4().hex}-{name}"
        asset = FileAsset.objects.create(
            attributes={"name": name, "type": file_type, "size": size},
            asset=key,
            size=size,
            workspace_id=page.workspace_id,
            project_id=project_id,
            page=page,
            created_by=request.user,
            entity_type=FileAsset.PAGE_ATTACHMENT,
        )
        upload_data = S3Storage(request=request).generate_presigned_post(
            object_name=key, file_type=storage_content_type(file_type), file_size=size
        )
        return Response(
            {"upload_data": upload_data, "asset_id": str(asset.id), "attachment": _serialize(asset)},
            status=status.HTTP_200_OK,
        )

    def patch(self, request, slug, project_id, page_id, pk):
        """Mark an upload as finished."""
        page, error = self._page(request, slug, project_id, page_id, write=True)
        if error:
            return error
        asset = self._attachment(page, project_id, pk)
        if asset is None:
            return _error("Attachment not found", status.HTTP_404_NOT_FOUND)
        asset.is_uploaded = True
        asset.save(update_fields=["is_uploaded"])
        if not asset.storage_metadata:
            get_asset_object_metadata.delay(asset_id=str(asset.id))
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request, slug, project_id, page_id, pk):
        page, error = self._page(request, slug, project_id, page_id, write=True)
        if error:
            return error
        asset = self._attachment(page, project_id, pk)
        if asset is None:
            return _error("Attachment not found", status.HTTP_404_NOT_FOUND)
        asset.is_deleted = True
        asset.deleted_at = timezone.now()
        asset.save(update_fields=["is_deleted", "deleted_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
