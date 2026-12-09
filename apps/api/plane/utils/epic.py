# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import transaction

# Module imports
from plane.db.models import Issue, IssueType, ProjectIssueType, StateGroup, Workspace

EPIC_TYPE_NAME = "Epic"


def epic_objects():
    """Epics with the same visibility rules ``Issue.issue_objects`` applies to work items.

    ``issue_objects`` excludes epics, so epic views start from here instead.
    """
    return (
        Issue.objects.filter(type__is_epic=True)
        .exclude(state__group=StateGroup.TRIAGE.value)
        .exclude(archived_at__isnull=False)
        .exclude(project__archived_at__isnull=False)
        .exclude(is_draft=True)
    )


def get_or_create_epic_type(project):
    """The workspace's epic issue type, enabled for ``project``; both created on first use.

    ``issue_types`` has no unique constraint for this (adding one needs a migration), so
    the workspace row is locked to stop two first epics from creating two epic types.
    """
    with transaction.atomic():
        Workspace.objects.select_for_update().only("id").get(pk=project.workspace_id)
        epic_type = (
            IssueType.objects.filter(workspace_id=project.workspace_id, is_epic=True).order_by("created_at").first()
        )
        if epic_type is None:
            epic_type = IssueType.objects.create(
                workspace_id=project.workspace_id,
                name=EPIC_TYPE_NAME,
                is_epic=True,
                level=1,
            )
        ProjectIssueType.objects.get_or_create(
            project_id=project.id,
            issue_type=epic_type,
            defaults={"workspace_id": project.workspace_id, "level": 1},
        )
    return epic_type
