# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Endpoints for moving work items and pages to another project.

Authorization is in the move services (plane/utils/move), checked on both the source
and the target inside the request, not here: the target comes from the body, and only
the service knows both ends. Every endpoint here is authenticated by BaseAPIView.
"""

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE
from plane.app.views.base import BaseAPIView
from plane.bgtasks.discord.kinds import PAGE_MOVED, WORK_ITEM_MOVED
from plane.bgtasks.discord_task import queue_moved_event
from plane.db.models import Project, WorkspaceMember
from plane.utils.move.common import MoveError
from plane.utils.move.issue import move_issue, plan_issue_move
from plane.utils.move.page import move_page, plan_page_move
from plane.utils.host import base_host
from plane.utils.move.resolve import resolve_issue, resolve_page


def _error(exc):
    return Response({"error": exc.message, "code": exc.code}, status=exc.status)


def _target(request):
    data = request.data if isinstance(request.data, dict) else {}
    return (
        str(data.get("target_workspace_slug") or ""),
        str(data.get("target_project_id") or ""),
        str(data.get("fingerprint") or ""),
    )


class IssueMovePreviewEndpoint(BaseAPIView):
    def post(self, request, slug, project_id, issue_id):
        target_slug, target_project_id, _ = _target(request)
        try:
            plan = plan_issue_move(request.user, slug, project_id, issue_id, target_slug, target_project_id)
        except MoveError as exc:
            return _error(exc)
        return Response({**plan.summary, "fingerprint": plan.fingerprint}, status=status.HTTP_200_OK)


class IssueMoveEndpoint(BaseAPIView):
    def post(self, request, slug, project_id, issue_id):
        target_slug, target_project_id, fingerprint = _target(request)
        try:
            result = move_issue(request.user, slug, project_id, issue_id, target_slug, target_project_id, fingerprint)
        except MoveError as exc:
            return _error(exc)
        # One announcement per move, for the item that was moved; its sub-items are counted.
        queue_moved_event(
            WORK_ITEM_MOVED,
            result["id"],
            {
                "actor_id": str(request.user.id),
                "from_project_id": str(project_id),
                "old_key": result["moved"][0]["old_key"],
                "new_key": result["key"],
                "sub_items": len(result["moved"]) - 1,
            },
            slug,
            base_host(request=request, is_app=True),
        )
        return Response(result, status=status.HTTP_200_OK)


class PageMovePreviewEndpoint(BaseAPIView):
    def post(self, request, slug, project_id, page_id):
        target_slug, target_project_id, _ = _target(request)
        try:
            plan = plan_page_move(request.user, slug, project_id, page_id, target_slug, target_project_id)
        except MoveError as exc:
            return _error(exc)
        return Response({**plan.summary, "fingerprint": plan.fingerprint}, status=status.HTTP_200_OK)


class PageMoveEndpoint(BaseAPIView):
    def post(self, request, slug, project_id, page_id):
        target_slug, target_project_id, fingerprint = _target(request)
        try:
            result = move_page(request.user, slug, project_id, page_id, target_slug, target_project_id, fingerprint)
        except MoveError as exc:
            return _error(exc)
        activity = {
            "actor_id": str(request.user.id),
            "from_project_id": str(project_id),
            "child_pages": len(result["moved"]) - 1,
        }
        site = base_host(request=request, is_app=True)
        queue_moved_event(PAGE_MOVED, result["id"], activity, result["workspace_slug"], site)
        if result["workspace_slug"] != slug:
            # The old workspace's channels hear that it left, not where it went.
            queue_moved_event(PAGE_MOVED, result["id"], {**activity, "side": "source"}, slug, site)
        return Response(result, status=status.HTTP_200_OK)


class MoveTargetsEndpoint(BaseAPIView):
    """Projects of a workspace the caller may move items into: active, not archived,
    and where the caller is an ADMIN or MEMBER. The move itself checks this again."""

    def get(self, request, slug):
        if not WorkspaceMember.objects.filter(member=request.user, workspace__slug=slug, is_active=True).exists():
            return Response({"error": "Not found.", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)
        projects = (
            Project.objects.filter(
                workspace__slug=slug,
                archived_at__isnull=True,
                project_projectmember__member=request.user,
                project_projectmember__is_active=True,
                project_projectmember__role__gte=ROLE.MEMBER.value,
            )
            .distinct()
            .order_by("name")
            .values("id", "name", "identifier", "logo_props")
        )
        return Response(list(projects), status=status.HTTP_200_OK)


class MovedEntityResolveEndpoint(BaseAPIView):
    """Where an item behind an old link is now. Only answers for callers who can see
    the item at its current place; everyone else gets 404."""

    def get(self, request, slug):
        kind = request.query_params.get("kind")
        try:
            if kind == "issue":
                result = resolve_issue(
                    request.user,
                    slug,
                    identifier=request.query_params.get("identifier"),
                    project_id=request.query_params.get("project_id"),
                    issue_id=request.query_params.get("id"),
                )
            elif kind == "page":
                result = resolve_page(
                    request.user, slug, request.query_params.get("project_id"), request.query_params.get("id")
                )
            else:
                return Response({"error": "Unknown kind.", "code": "bad_kind"}, status=status.HTTP_400_BAD_REQUEST)
        except MoveError as exc:
            return _error(exc)
        return Response(result, status=status.HTTP_200_OK)
