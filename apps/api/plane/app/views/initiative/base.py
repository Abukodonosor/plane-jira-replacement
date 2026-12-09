# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db.models import Count, Q, Sum

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE, allow_permission, visible_issue_q
from plane.app.serializers import InitiativeSerializer
from plane.app.views.base import BaseAPIView
from plane.db.models import (
    Initiative,
    InitiativeEpic,
    InitiativeProject,
    Issue,
    Project,
    ProjectMember,
    StateGroup,
    Workspace,
    WorkspaceMember,
)
from plane.utils.estimate import estimate_value_as_float
from plane.utils.uuid import is_valid_uuid

# Initiatives are planning data: workspace guests get no access at all.
INITIATIVE_ROLES = [ROLE.ADMIN, ROLE.MEMBER]
# Project roles that may link or unlink that project (or its epics); project guests only view.
LINKING_PROJECT_ROLES = (ROLE.ADMIN.value, ROLE.MEMBER.value)
EPIC_SEARCH_LIMIT = 20

NOT_FOUND = {"error": "Initiative not found."}


def is_uuid(value):
    return isinstance(value, str) and is_valid_uuid(value)


def empty_progress():
    return {
        "total_work_items": 0,
        "completed_work_items": 0,
        "total_estimate_points": 0,
        "completed_estimate_points": 0,
    }


def add_progress(total, part):
    for key in total:
        total[key] += part[key]


def epic_work_items(epic_ids):
    # Issue.objects, not issue_objects: work archived after it was finished still counts towards
    # the goal. Drafts and triage were never accepted as work.
    return (
        Issue.objects.filter(parent_id__in=epic_ids, project__deleted_at__isnull=True)
        .exclude(is_draft=True)
        .exclude(state__group=StateGroup.TRIAGE.value)
    )


def epic_progress(epic_ids):
    """Work item and estimate point roll-up per epic: {epic_id: progress}."""
    epic_ids = list(epic_ids)
    progress = {epic_id: empty_progress() for epic_id in epic_ids}
    if not epic_ids:
        return progress
    completed = Q(state__group=StateGroup.COMPLETED.value)
    for row in (
        epic_work_items(epic_ids)
        .values("parent_id")
        .annotate(total=Count("id", distinct=True), completed=Count("id", filter=completed, distinct=True))
    ):
        progress[row["parent_id"]]["total_work_items"] = row["total"]
        progress[row["parent_id"]]["completed_work_items"] = row["completed"]
    for row in (
        epic_work_items(epic_ids)
        .filter(estimate_point__estimate__type="points")
        .annotate(value_as_float=estimate_value_as_float())
        .values("parent_id")
        .annotate(total=Sum("value_as_float"), completed=Sum("value_as_float", filter=completed))
    ):
        progress[row["parent_id"]]["total_estimate_points"] = row["total"] or 0
        progress[row["parent_id"]]["completed_estimate_points"] = row["completed"] or 0
    return progress


def live_epic_links(**filters):
    # A soft-deleted epic (or one in a soft-deleted project) leaves the initiative even if the
    # background cascade has not reached the link yet.
    return InitiativeEpic.objects.filter(
        epic__deleted_at__isnull=True, epic__project__deleted_at__isnull=True, **filters
    )


def live_project_links(**filters):
    return InitiativeProject.objects.filter(project__deleted_at__isnull=True, **filters)


def member_project_ids(user, slug, roles=None):
    """Projects of the workspace the user is an active member of, optionally with one of `roles`."""
    memberships = ProjectMember.objects.filter(
        member=user, workspace__slug=slug, is_active=True, project__deleted_at__isnull=True
    )
    if roles:
        memberships = memberships.filter(role__in=roles)
    return memberships.values_list("project_id", flat=True)


def visible_epics(user, slug):
    """Epics in the user's projects that the user may see (restricted project guests only see
    their own work items, so the same rule applies to epics)."""
    return Issue.objects.filter(
        workspace__slug=slug,
        type__is_epic=True,
        project_id__in=member_project_ids(user, slug),
        id__in=Issue.objects.filter(visible_issue_q(user), workspace__slug=slug, type__is_epic=True).values("id"),
    )


def linkable_epics(user, slug):
    return Issue.objects.filter(
        workspace__slug=slug,
        type__is_epic=True,
        project_id__in=member_project_ids(user, slug, LINKING_PROJECT_ROLES),
    )


def get_initiative(slug, pk):
    return Initiative.objects.filter(workspace__slug=slug, pk=pk).first()


def initiative_payloads(initiatives, user, slug):
    """Serialise initiatives with what this user may see of their links, plus progress.

    Progress covers every linked epic, also those in projects the user is not a member of:
    it measures the goal, which is the same for everyone, and exposes counts only."""
    initiatives = list(initiatives)
    initiative_ids = [initiative.id for initiative in initiatives]

    epic_links = list(live_epic_links(initiative_id__in=initiative_ids).values("initiative_id", "epic_id"))
    progress_by_epic = epic_progress({link["epic_id"] for link in epic_links})
    visible_epic_ids = set(
        visible_epics(user, slug).filter(id__in=progress_by_epic.keys()).values_list("id", flat=True)
    )
    visible_project_ids = set(member_project_ids(user, slug))
    project_links = live_project_links(initiative_id__in=initiative_ids, project_id__in=visible_project_ids).values(
        "initiative_id", "project_id"
    )

    extra = {
        initiative_id: {"progress": empty_progress(), "project_ids": [], "epic_ids": []}
        for initiative_id in initiative_ids
    }
    for link in epic_links:
        add_progress(extra[link["initiative_id"]]["progress"], progress_by_epic[link["epic_id"]])
        if link["epic_id"] in visible_epic_ids:
            extra[link["initiative_id"]]["epic_ids"].append(link["epic_id"])
    for link in project_links:
        extra[link["initiative_id"]]["project_ids"].append(link["project_id"])

    return [{**InitiativeSerializer(initiative).data, **extra[initiative.id]} for initiative in initiatives]


class InitiativeEndpoint(BaseAPIView):
    """Workspace initiatives. Admins and members view, create and edit; admins and the creator
    delete."""

    def _serializer(self, slug, *args, **kwargs):
        workspace = Workspace.objects.get(slug=slug)
        return InitiativeSerializer(*args, context={"workspace_id": workspace.id}, **kwargs)

    def _payload(self, request, slug, initiative):
        return initiative_payloads([initiative], request.user, slug)[0]

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def get(self, request, slug, pk=None):
        if pk:
            initiative = get_initiative(slug, pk)
            if not initiative:
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            return Response(self._payload(request, slug, initiative))

        initiatives = Initiative.objects.filter(workspace__slug=slug).order_by("-created_at")
        status_filter = request.GET.get("status")
        if status_filter:
            if status_filter not in Initiative.Status.values:
                return Response({"error": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            initiatives = initiatives.filter(status=status_filter)
        return Response(initiative_payloads(initiatives, request.user, slug))

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def post(self, request, slug):
        serializer = self._serializer(slug, data=request.data)
        if serializer.is_valid():
            initiative = serializer.save(workspace_id=serializer.context["workspace_id"])
            return Response(self._payload(request, slug, initiative), status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def patch(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        serializer = self._serializer(slug, initiative, data=request.data, partial=True)
        if serializer.is_valid():
            initiative = serializer.save()
            return Response(self._payload(request, slug, initiative))
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def delete(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        # Checked here rather than with allow_permission(creator=True), which would also let a
        # creator who has since been made a guest delete it.
        is_admin = WorkspaceMember.objects.filter(
            workspace__slug=slug, member=request.user, is_active=True, role=ROLE.ADMIN.value
        ).exists()
        if not is_admin and initiative.created_by_id != request.user.id:
            return Response(
                {"error": "Only workspace admins and the creator can delete an initiative."},
                status=status.HTTP_403_FORBIDDEN,
            )
        # Soft delete; the background cascade soft-deletes the links as well.
        initiative.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeProjectEndpoint(BaseAPIView):
    """Projects linked to an initiative. Only projects the user is a member of are listed, and
    only those they are an admin or member of can be linked or unlinked."""

    def _payload(self, project, progress):
        return {
            "id": project.id,
            "name": project.name,
            "identifier": project.identifier,
            "logo_props": project.logo_props,
            "archived_at": project.archived_at,
            "progress": progress,
        }

    def _project_progress(self, initiative, project_ids):
        # A project's progress within the initiative: the roll-up of the initiative's epics in it.
        epic_links = list(
            live_epic_links(initiative=initiative, epic__project_id__in=project_ids).values(
                "epic_id", "epic__project_id"
            )
        )
        progress_by_epic = epic_progress(link["epic_id"] for link in epic_links)
        progress = {project_id: empty_progress() for project_id in project_ids}
        for link in epic_links:
            add_progress(progress[link["epic__project_id"]], progress_by_epic[link["epic_id"]])
        return progress

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def get(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        projects = list(
            Project.objects.filter(
                id__in=live_project_links(initiative=initiative).values("project_id"),
            )
            .filter(id__in=member_project_ids(request.user, slug))
            .order_by("name")
        )
        progress = self._project_progress(initiative, [project.id for project in projects])
        return Response([self._payload(project, progress[project.id]) for project in projects])

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def post(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        project_id = request.data.get("project_id")
        project = (
            Project.objects.filter(
                workspace__slug=slug,
                id__in=member_project_ids(request.user, slug, LINKING_PROJECT_ROLES),
                pk=project_id,
            ).first()
            if is_uuid(project_id)
            else None
        )
        if not project:
            # One message for unknown, other-workspace and not-a-member projects alike.
            return Response(
                {"project_id": "Select a project of this workspace that you are a member of."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        _, created = InitiativeProject.objects.get_or_create(
            initiative=initiative, project=project, defaults={"workspace_id": initiative.workspace_id}
        )
        progress = self._project_progress(initiative, [project.id])[project.id]
        return Response(
            self._payload(project, progress), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def delete(self, request, slug, pk, project_id):
        link = InitiativeProject.objects.filter(
            initiative__workspace__slug=slug,
            initiative__deleted_at__isnull=True,
            initiative_id=pk,
            project_id=project_id,
            project_id__in=member_project_ids(request.user, slug, LINKING_PROJECT_ROLES),
        ).first()
        if not link:
            return Response({"error": "Linked project not found."}, status=status.HTTP_404_NOT_FOUND)
        link.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def epic_payload(epic, progress):
    return {
        "id": epic.id,
        "name": epic.name,
        "sequence_id": epic.sequence_id,
        "project_id": epic.project_id,
        "project_identifier": epic.project.identifier,
        "state_id": epic.state_id,
        "state_group": epic.state.group if epic.state_id else None,
        "progress": progress,
    }


class InitiativeEpicEndpoint(BaseAPIView):
    """Epics linked to an initiative, with the progress of their work items. Only epics the user
    can see are listed, and only epics of projects they are an admin or member of can be linked
    or unlinked."""

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def get(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        epics = list(
            visible_epics(request.user, slug)
            .filter(id__in=live_epic_links(initiative=initiative).values("epic_id"))
            .select_related("project", "state")
            .order_by("project__identifier", "sequence_id")
        )
        progress = epic_progress(epic.id for epic in epics)
        return Response([epic_payload(epic, progress[epic.id]) for epic in epics])

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def post(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        epic_id = request.data.get("epic_id")
        issue = (
            Issue.objects.filter(
                workspace__slug=slug,
                project_id__in=member_project_ids(request.user, slug, LINKING_PROJECT_ROLES),
                pk=epic_id,
            )
            .select_related("project", "state", "type")
            .first()
            if is_uuid(epic_id)
            else None
        )
        if not issue:
            # One message for unknown, other-workspace and not-a-member work items alike.
            return Response(
                {"epic_id": "Select an epic of a project in this workspace that you are a member of."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not (issue.type_id and issue.type.is_epic):
            return Response(
                {"epic_id": "Only epics can be linked to an initiative."}, status=status.HTTP_400_BAD_REQUEST
            )
        _, created = InitiativeEpic.objects.get_or_create(
            initiative=initiative, epic=issue, defaults={"workspace_id": initiative.workspace_id}
        )
        return Response(
            epic_payload(issue, epic_progress([issue.id])[issue.id]),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def delete(self, request, slug, pk, epic_id):
        link = InitiativeEpic.objects.filter(
            initiative__workspace__slug=slug,
            initiative__deleted_at__isnull=True,
            initiative_id=pk,
            epic_id=epic_id,
            epic__project_id__in=member_project_ids(request.user, slug, LINKING_PROJECT_ROLES),
        ).first()
        if not link:
            return Response({"error": "Linked epic not found."}, status=status.HTTP_404_NOT_FOUND)
        link.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeEpicSearchEndpoint(BaseAPIView):
    """Epics the user could link to the initiative: epics of their projects (as admin or member)
    that are not linked yet. Lets clients pick epics without a separate epics API."""

    @allow_permission(INITIATIVE_ROLES, level="WORKSPACE")
    def get(self, request, slug, pk):
        initiative = get_initiative(slug, pk)
        if not initiative:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        epics = linkable_epics(request.user, slug).exclude(
            id__in=live_epic_links(initiative=initiative).values("epic_id")
        )
        project_id = request.GET.get("project_id")
        if project_id:
            if not is_uuid(project_id):
                return Response({"error": "project_id must be a UUID."}, status=status.HTTP_400_BAD_REQUEST)
            epics = epics.filter(project_id=project_id)
        search = request.GET.get("search", "").strip()
        if search:
            search_filter = Q(name__icontains=search) | Q(project__identifier__iexact=search)
            # "PROJ-12" or "12" finds the epic by its work item id.
            identifier, _, sequence = search.rpartition("-")
            if sequence.isdigit():
                by_id = Q(sequence_id=int(sequence))
                search_filter |= by_id & Q(project__identifier__iexact=identifier) if identifier else by_id
            epics = epics.filter(search_filter)
        epics = list(
            epics.select_related("project", "state").order_by("project__identifier", "-sequence_id")[:EPIC_SEARCH_LIMIT]
        )
        progress = epic_progress(epic.id for epic in epics)
        return Response([epic_payload(epic, progress[epic.id]) for epic in epics])
