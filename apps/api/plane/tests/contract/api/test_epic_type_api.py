# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The public API creates work items only: an epic type, or another workspace's type, is refused.

Epics are made through the app's epics endpoints, which keep them top-level and out of cycles.
"""

import pytest
from rest_framework import status

from plane.db.models import Cycle, CycleIssue, Issue, IssueType, Project, ProjectMember, Workspace
from plane.utils.epic import get_or_create_epic_type


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="P", identifier="P", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    return project


def work_items_url(project):
    return f"/api/v1/workspaces/{project.workspace.slug}/projects/{project.id}/work-items/"


@pytest.mark.contract
@pytest.mark.django_db
class TestPublicApiEpicType:
    def test_epic_type_is_refused(self, api_key_client, project):
        epic_type = get_or_create_epic_type(project)

        response = api_key_client.post(
            work_items_url(project), {"name": "Sneaky", "type_id": str(epic_type.id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Issue.objects.filter(name="Sneaky").exists()

    def test_type_from_another_workspace_is_refused(self, api_key_client, project, create_user):
        elsewhere = Workspace.objects.create(name="Elsewhere", owner=create_user, slug="elsewhere")
        foreign_type = IssueType.objects.create(workspace=elsewhere, name="Bug")

        response = api_key_client.post(
            work_items_url(project), {"name": "Foreign", "type_id": str(foreign_type.id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_own_work_item_type_is_accepted(self, api_key_client, project):
        bug = IssueType.objects.create(workspace=project.workspace, name="Bug")

        response = api_key_client.post(work_items_url(project), {"name": "Bug", "type_id": str(bug.id)}, format="json")

        assert response.status_code == status.HTTP_201_CREATED, response.data
        assert Issue.objects.get(pk=response.data["id"]).type_id == bug.id

    def test_epic_cannot_be_added_to_a_cycle(self, api_key_client, workspace, project, create_user):
        epic = Issue(name="Epic", project=project, workspace=workspace, type=get_or_create_epic_type(project))
        epic.save(created_by_id=create_user.id)
        cycle = Cycle.objects.create(name="Sprint", project=project, workspace=workspace, owned_by=create_user)
        url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/cycles/{cycle.id}/cycle-issues/"

        response = api_key_client.post(url, {"issues": [str(epic.id)]}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not CycleIssue.objects.filter(cycle=cycle).exists()
