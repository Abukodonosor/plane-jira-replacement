# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Epics: issues whose type is the workspace's epic type; their work items are their children.

The views reuse the work item views and swap in epic querysets, so epics get the same
filters, grouping, permissions and activity as work items.
"""

# Django imports
from django.core.exceptions import ValidationError
from django.db.models import Count, Q, Sum
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE, allow_permission, issue_hidden_from_guest
from plane.app.views.base import BaseAPIView
from plane.app.views.issue.base import IssueDetailEndpoint, IssueViewSet
from plane.app.views.issue.sub_issue import SubIssuesEndpoint
from plane.db.models import Issue, ProjectMember, StateGroup
from plane.utils.epic import epic_objects, get_or_create_epic_type
from plane.utils.estimate import estimate_value_as_float


def is_restricted_guest(user, slug, project_id):
    """A guest of a project that hides other people's work from guests."""
    return ProjectMember.objects.filter(
        workspace__slug=slug,
        project_id=project_id,
        member=user,
        role=ROLE.GUEST.value,
        is_active=True,
        project__guest_view_all_features=False,
    ).exists()


def epic_exists(slug, project_id, epic_id):
    return Issue.objects.filter(pk=epic_id, workspace__slug=slug, project_id=project_id, type__is_epic=True).exists()


class EpicViewSet(IssueViewSet):
    def get_queryset(self):
        return epic_objects().filter(project_id=self.kwargs.get("project_id"), workspace__slug=self.kwargs.get("slug"))

    def get_detail_queryset(self):
        return Issue.objects.filter(type__is_epic=True)

    def get_create_issue_type(self, project):
        return get_or_create_epic_type(project)

    @allow_permission([ROLE.ADMIN], creator=True, model=Issue)
    def destroy(self, request, slug, project_id, pk=None):
        epic = self.get_detail_queryset().filter(workspace__slug=slug, project_id=project_id, pk=pk).first()
        if epic is None:
            return Response({"error": "Epic not found"}, status=status.HTTP_404_NOT_FOUND)
        # parent is ON DELETE CASCADE and soft deletion follows it, so deleting the epic would
        # delete its work items too. Removing an epic should only ungroup them.
        Issue.objects.filter(parent=epic).update(parent=None, updated_at=timezone.now())
        return super().destroy(request, slug=slug, project_id=project_id, pk=pk)


class EpicDetailEndpoint(IssueDetailEndpoint):
    def get_base_queryset(self):
        return epic_objects()


class EpicIssuesEndpoint(SubIssuesEndpoint):
    """An epic's work items: list them (GET) and add existing ones (POST).

    A work item is removed by clearing its parent on the work item itself.
    """

    def get_parent_queryset(self):
        return epic_objects()

    def get(self, request, slug, project_id, issue_id):
        if not epic_exists(slug, project_id, issue_id):
            return Response({"error": "Epic not found"}, status=status.HTTP_404_NOT_FOUND)
        return super().get(request, slug, project_id, issue_id)

    def post(self, request, slug, project_id, issue_id):
        work_item_ids = request.data.get("sub_issue_ids", [])
        if not isinstance(work_item_ids, list):
            return Response({"error": "sub_issue_ids must be a list"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            found = Issue.objects.filter(id__in=work_item_ids, workspace__slug=slug, project_id=project_id).count()
        except ValidationError:
            return Response({"error": "sub_issue_ids must be work item ids"}, status=status.HTTP_400_BAD_REQUEST)
        # The work item endpoint skips unknown ids; for an epic, fail loudly so a work item from
        # another project is never reported as added. Epics get their own error below.
        if found != len(set(map(str, work_item_ids))):
            return Response(
                {"error": "Work items must belong to this project"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().post(request, slug, project_id, issue_id)


class EpicProgressEndpoint(BaseAPIView):
    """Completed out of total work items, and estimate points, per epic.

    Without ``epic_id`` it answers for every epic of the project, for the epics list.
    """

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id, epic_id=None):
        epics = epic_objects().filter(workspace__slug=slug, project_id=project_id)
        restricted = is_restricted_guest(request.user, slug, project_id)
        if epic_id is not None:
            if not epic_exists(slug, project_id, epic_id):
                return Response({"error": "Epic not found"}, status=status.HTTP_404_NOT_FOUND)
            if issue_hidden_from_guest(request, slug, project_id, epic_id):
                return Response(
                    {"error": "You are not allowed to view this epic"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            epic_ids = [epic_id]
        else:
            if restricted:
                epics = epics.filter(created_by=request.user)
            epic_ids = list(epics.values_list("id", flat=True))

        # issue_objects: archived, draft and triage work items are not part of the plan.
        work_items = Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, parent_id__in=epic_ids)
        if restricted:
            # Same rule as the epic's work item list: a restricted guest sees only their own.
            work_items = work_items.filter(created_by=request.user)

        completed = Q(state__group=StateGroup.COMPLETED.value)
        counts = {
            row["parent_id"]: row
            for row in work_items.values("parent_id").annotate(
                total=Count("id", distinct=True),
                completed=Count("id", filter=completed, distinct=True),
                cancelled=Count("id", filter=Q(state__group=StateGroup.CANCELLED.value), distinct=True),
            )
        }
        points = {
            row["parent_id"]: row
            for row in work_items.filter(estimate_point__estimate__type="points")
            .annotate(value_as_float=estimate_value_as_float())
            .values("parent_id")
            .annotate(
                total_points=Sum("value_as_float"),
                completed_points=Sum("value_as_float", filter=completed),
            )
        }

        def progress(epic_id):
            count = counts.get(epic_id, {})
            point = points.get(epic_id, {})
            return {
                "epic_id": str(epic_id),
                "total_work_items": count.get("total", 0),
                "completed_work_items": count.get("completed", 0),
                "cancelled_work_items": count.get("cancelled", 0),
                "total_estimate_points": point.get("total_points") or 0,
                "completed_estimate_points": point.get("completed_points") or 0,
            }

        if epic_id is not None:
            return Response(progress(epic_id), status=status.HTTP_200_OK)
        return Response([progress(pk) for pk in epic_ids], status=status.HTTP_200_OK)
