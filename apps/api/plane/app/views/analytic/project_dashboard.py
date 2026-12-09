# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import uuid
from datetime import timedelta

# Third party imports
import pytz
from rest_framework import status
from rest_framework.response import Response

# Django imports
from django.db.models import (
    Avg,
    Count,
    DateTimeField,
    DurationField,
    Exists,
    ExpressionWrapper,
    F,
    Min,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

# Module imports
from plane.app.permissions import ROLE, allow_permission, visible_issue_q
from plane.app.views.base import BaseAPIView
from plane.db.models import (
    Cycle,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueRelation,
    Module,
    Project,
    State,
    StateGroup,
    User,
)
from plane.utils.estimate import estimate_value_as_float

OPEN_STATE_GROUPS = [StateGroup.BACKLOG.value, StateGroup.UNSTARTED.value, StateGroup.STARTED.value]
CLOSED_STATE_GROUPS = [StateGroup.COMPLETED.value, StateGroup.CANCELLED.value]

DEFAULT_STALLED_DAYS = 7
MAX_STALLED_DAYS = 365
DEFAULT_LIST_LIMIT = 10
MAX_LIST_LIMIT = 50


class BadQueryParam(Exception):
    pass


def bounded_int_param(request, name, default, maximum):
    raw = request.GET.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise BadQueryParam(f"{name} must be a number")
    if not 1 <= value <= maximum:
        raise BadQueryParam(f"{name} must be between 1 and {maximum}")
    return value


def open_work_items(slug, project_id):
    # issue_objects already drops drafts, triage, archived and deleted work items.
    return Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, state__group__in=OPEN_STATE_GROUPS)


def days(duration):
    return round(duration.total_seconds() / 86400, 1) if duration is not None else None


class ProjectWorkloadEndpoint(BaseAPIView):
    """Open work per assignee, to spot who is overloaded or holding overdue work."""

    def _scope_filter(self, request, slug, project_id):
        """The optional cycle_id / module_id filter, bound to this project."""
        cycle_id = request.GET.get("cycle_id")
        module_id = request.GET.get("module_id")
        if cycle_id and module_id:
            raise BadQueryParam("Filter by cycle_id or module_id, not both")
        for name, value, model in (("cycle_id", cycle_id, Cycle), ("module_id", module_id, Module)):
            if not value:
                continue
            try:
                uuid.UUID(value)
            except ValueError:
                raise BadQueryParam(f"{name} must be a valid id")
            # Without this an id from another project would silently return an empty workload.
            if not model.objects.filter(pk=value, project_id=project_id, workspace__slug=slug).exists():
                raise BadQueryParam(f"{name} does not belong to this project")
            if model is Cycle:
                return Q(issue_cycle__cycle_id=value, issue_cycle__deleted_at__isnull=True)
            return Q(issue_module__module_id=value, issue_module__deleted_at__isnull=True)
        return None

    @staticmethod
    def _metrics(today):
        return {
            "backlog": Count("id", filter=Q(state__group=StateGroup.BACKLOG.value), distinct=True),
            "unstarted": Count("id", filter=Q(state__group=StateGroup.UNSTARTED.value), distinct=True),
            "started": Count("id", filter=Q(state__group=StateGroup.STARTED.value), distinct=True),
            "overdue": Count("id", filter=Q(target_date__lt=today), distinct=True),
            "estimate_points": Sum(estimate_value_as_float(), filter=Q(estimate_point__estimate__type="points")),
        }

    @staticmethod
    def _row(metrics, assignee_id=None, display_name=None):
        return {
            "assignee_id": assignee_id,
            "display_name": display_name,
            "backlog": metrics["backlog"],
            "unstarted": metrics["unstarted"],
            "started": metrics["started"],
            "total": metrics["backlog"] + metrics["unstarted"] + metrics["started"],
            "overdue": metrics["overdue"],
            "estimate_points": metrics["estimate_points"] or 0,
        }

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        try:
            scope = self._scope_filter(request, slug, project_id)
        except BadQueryParam as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        issues = open_work_items(slug, project_id)
        if scope is not None:
            issues = Issue.issue_objects.filter(pk__in=issues.filter(scope).values("id"))

        # "Overdue" is about the team's calendar day, not the server's.
        project_tz = Project.objects.values_list("timezone", flat=True).get(pk=project_id)
        today = timezone.now().astimezone(pytz.timezone(project_tz or "UTC")).date()
        metrics = self._metrics(today)

        # A work item with several assignees counts in full for each of them.
        per_assignee = list(
            issues.filter(issue_assignee__deleted_at__isnull=True, issue_assignee__assignee__isnull=False)
            .values(assignee=F("issue_assignee__assignee_id"))
            .annotate(**metrics)
        )
        names = dict(
            User.objects.filter(pk__in=[row["assignee"] for row in per_assignee]).values_list("id", "display_name")
        )
        assignees = sorted(
            (self._row(row, row["assignee"], names.get(row["assignee"])) for row in per_assignee),
            key=lambda row: (-row["total"], row["display_name"] or ""),
        )

        unassigned = issues.exclude(
            Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee__isnull=False))
        ).aggregate(**metrics)

        return Response(
            {"assignees": assignees, "unassigned": self._row(unassigned)},
            status=status.HTTP_200_OK,
        )


class ProjectBottlenecksEndpoint(BaseAPIView):
    """Where open work piles up: per-state ages, stalled work items and blocked work items."""

    @staticmethod
    def _with_state_since(queryset):
        # The last state change marks when the work item entered its current state; a work item
        # that never changed state has been in it since it was created.
        last_state_change = (
            IssueActivity.objects.filter(issue_id=OuterRef("pk"), field="state")
            .order_by("-created_at")
            .values("created_at")[:1]
        )
        return queryset.annotate(state_since=Coalesce(Subquery(last_state_change), F("created_at")))

    def _state_ages(self, slug, project_id, issues, now):
        age = ExpressionWrapper(
            Value(now, output_field=DateTimeField()) - F("state_since"), output_field=DurationField()
        )
        stats = {
            row["state_id"]: row
            for row in self._with_state_since(issues)
            .values("state_id")
            .annotate(count=Count("id"), oldest_since=Min("state_since"), average_age=Avg(age))
        }
        states = State.objects.filter(
            workspace__slug=slug, project_id=project_id, group__in=OPEN_STATE_GROUPS
        ).order_by("sequence")
        results = []
        for state in states:
            row = stats.get(state.id)
            results.append(
                {
                    "id": state.id,
                    "name": state.name,
                    "group": state.group,
                    "color": state.color,
                    "open_work_items": row["count"] if row else 0,
                    "average_age_days": days(row["average_age"]) if row else None,
                    "oldest_age_days": days(now - row["oldest_since"]) if row else None,
                }
            )
        return results

    def _stalled(self, issues, now, stalled_days, limit):
        stalled = self._with_state_since(issues.filter(state__group=StateGroup.STARTED.value)).filter(
            state_since__lt=now - timedelta(days=stalled_days)
        )
        rows = list(
            stalled.order_by("state_since", "sequence_id").values(
                "id", "name", "sequence_id", "priority", "state_id", "state__name", "state_since"
            )[:limit]
        )
        assignees = {}
        for issue_id, assignee_id in IssueAssignee.objects.filter(
            issue_id__in=[row["id"] for row in rows], assignee__isnull=False
        ).values_list("issue_id", "assignee_id"):
            assignees.setdefault(issue_id, []).append(assignee_id)
        return {
            "threshold_days": stalled_days,
            "count": stalled.count(),
            "work_items": [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "sequence_id": row["sequence_id"],
                    "priority": row["priority"],
                    "state_id": row["state_id"],
                    "state_name": row["state__name"],
                    "days_in_state": days(now - row["state_since"]),
                    "assignee_ids": assignees.get(row["id"], []),
                }
                for row in rows
            ],
        }

    def _blocked(self, request, slug, issues, limit):
        # IssueRelation(issue=A, related_issue=B, relation_type="blocked_by") reads "A is blocked
        # by B"; a "blocking" relation is stored the same way with the two sides swapped.
        open_blockers = Issue.objects.filter(workspace__slug=slug).exclude(state__group__in=CLOSED_STATE_GROUPS)
        relations = list(
            IssueRelation.objects.filter(
                relation_type="blocked_by",
                issue_id__in=issues.values("id"),
                related_issue_id__in=open_blockers.values("id"),
            ).values_list("issue_id", "related_issue_id")
        )
        blockers_of = {}
        for issue_id, blocker_id in relations:
            blockers_of.setdefault(issue_id, set()).add(blocker_id)

        # Relations cross projects: only name blockers the caller may open, the rest are counted.
        visible_blockers = {
            row["id"]: row
            for row in Issue.objects.filter(pk__in={blocker for _, blocker in relations})
            .filter(pk__in=Issue.objects.filter(visible_issue_q(request.user)).values("id"))
            .values("id", "name", "sequence_id", "project_id", "project__identifier")
        }

        rows = list(
            issues.filter(pk__in=list(blockers_of))
            .order_by("sequence_id")
            .values("id", "name", "sequence_id", "priority", "state_id", "state__name")[:limit]
        )
        work_items = []
        for row in rows:
            blocker_ids = blockers_of[row["id"]]
            shown = sorted(
                (visible_blockers[blocker] for blocker in blocker_ids if blocker in visible_blockers),
                key=lambda blocker: (blocker["project__identifier"], blocker["sequence_id"]),
            )
            work_items.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "sequence_id": row["sequence_id"],
                    "priority": row["priority"],
                    "state_id": row["state_id"],
                    "state_name": row["state__name"],
                    "blockers": [
                        {
                            "id": blocker["id"],
                            "name": blocker["name"],
                            "sequence_id": blocker["sequence_id"],
                            "project_id": blocker["project_id"],
                            "project_identifier": blocker["project__identifier"],
                        }
                        for blocker in shown
                    ],
                    "hidden_blocker_count": len(blocker_ids) - len(shown),
                }
            )
        return {"count": len(blockers_of), "work_items": work_items}

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def get(self, request, slug, project_id):
        try:
            stalled_days = bounded_int_param(request, "stalled_days", DEFAULT_STALLED_DAYS, MAX_STALLED_DAYS)
            limit = bounded_int_param(request, "limit", DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT)
        except BadQueryParam as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        issues = open_work_items(slug, project_id)
        return Response(
            {
                "states": self._state_ages(slug, project_id, issues, now),
                "stalled": self._stalled(issues, now, stalled_days, limit),
                "blocked": self._blocked(request, slug, issues, limit),
            },
            status=status.HTTP_200_OK,
        )
