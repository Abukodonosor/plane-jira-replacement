# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import Cycle, Issue, StateGroup
from plane.utils.estimate import estimate_value_as_float

DEFAULT_CYCLE_COUNT = 6
MAX_CYCLE_COUNT = 24


class CycleVelocityEndpoint(BaseAPIView):
    """Work finished per completed cycle, oldest first, for a project velocity chart."""

    def _cycle_issues(self, project_id, cycle_ids):
        # Issue.objects, not issue_objects: archiving a finished work item later must not
        # erase it from the cycle it was done in. Drafts and triage were never committed work.
        return (
            Issue.objects.filter(
                project_id=project_id,
                issue_cycle__cycle_id__in=cycle_ids,
                issue_cycle__deleted_at__isnull=True,
            )
            .exclude(is_draft=True)
            .exclude(state__group=StateGroup.TRIAGE.value)
            .annotate(cycle_id=F("issue_cycle__cycle_id"))
        )

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        try:
            cycle_count = int(request.GET.get("cycles", DEFAULT_CYCLE_COUNT))
        except ValueError:
            return Response({"error": "cycles must be a number"}, status=status.HTTP_400_BAD_REQUEST)
        if not 1 <= cycle_count <= MAX_CYCLE_COUNT:
            return Response(
                {"error": f"cycles must be between 1 and {MAX_CYCLE_COUNT}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cycles = list(
            Cycle.objects.filter(
                workspace__slug=slug,
                project_id=project_id,
                start_date__isnull=False,
                end_date__lt=timezone.now(),
            ).order_by("-end_date")[:cycle_count]
        )
        cycle_ids = [cycle.id for cycle in cycles]

        live_counts = {
            row["cycle_id"]: row
            for row in self._cycle_issues(project_id, cycle_ids)
            .values("cycle_id")
            .annotate(
                total=Count("id", distinct=True),
                completed=Count("id", filter=Q(state__group=StateGroup.COMPLETED.value), distinct=True),
            )
        }
        # A cycle transfer moves only unfinished work items, so the finished ones (and their
        # points) are still in the cycle and can be summed live.
        completed_points = {
            row["cycle_id"]: row["points"]
            for row in self._cycle_issues(project_id, cycle_ids)
            .filter(state__group=StateGroup.COMPLETED.value, estimate_point__estimate__type="points")
            .annotate(value_as_float=estimate_value_as_float())
            .values("cycle_id")
            .annotate(points=Sum("value_as_float"))
        }

        results = []
        for cycle in reversed(cycles):
            live = live_counts.get(cycle.id, {})
            # After a transfer the unfinished items have left the cycle; the snapshot taken at
            # transfer time is the only record of what was committed.
            snapshot = cycle.progress_snapshot or {}
            results.append(
                {
                    "id": cycle.id,
                    "name": cycle.name,
                    "start_date": cycle.start_date,
                    "end_date": cycle.end_date,
                    "committed_work_items": snapshot.get("total_issues", live.get("total", 0)),
                    "completed_work_items": snapshot.get("completed_issues", live.get("completed", 0)),
                    "completed_estimate_points": completed_points.get(cycle.id) or 0,
                }
            )

        cycles_measured = len(results) or 1
        return Response(
            {
                "cycles": results,
                "average_completed_work_items": sum(r["completed_work_items"] for r in results) / cycles_measured,
                "average_completed_estimate_points": sum(r["completed_estimate_points"] for r in results)
                / cycles_measured,
            },
            status=status.HTTP_200_OK,
        )
