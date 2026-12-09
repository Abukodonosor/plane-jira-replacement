# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    Issue,
    IssueType,
    Project,
    ProjectIssueType,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.utils.epic import get_or_create_epic_type


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Epics", identifier="EPC", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def other_project(db, workspace, create_user):
    project = Project.objects.create(name="Other", identifier="OTH", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def states(project, workspace):
    return {
        group: State.objects.create(name=group, project=project, workspace=workspace, group=group)
        for group in ("backlog", "started", "completed", "cancelled")
    }


def add_member(workspace, project, role):
    uid = uuid4().hex[:8]
    user = User.objects.create(email=f"{uid}@plane.so", username=f"user_{uid}")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    ProjectMember.objects.create(project=project, member=user, role=role, is_active=True)
    return user


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def make_epic(project, name="Epic", author=None, **extra):
    epic = Issue(
        name=name, project=project, workspace=project.workspace, type=get_or_create_epic_type(project), **extra
    )
    epic.save(created_by_id=author.id if author else None)
    return epic


def make_work_item(project, name="Work item", author=None, **extra):
    issue = Issue(name=name, project=project, workspace=project.workspace, **extra)
    issue.save(created_by_id=author.id if author else None)
    return issue


def epics_url(project, suffix=""):
    return f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/epics/{suffix}"


def issues_url(project, suffix=""):
    return f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/issues/{suffix}"


def listed_ids(response):
    return {row["id"] for row in response.json()["results"]}


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicCrud:
    def test_create_makes_an_epic_of_the_workspace_epic_type(self, session_client, workspace, project, other_project):
        first = session_client.post(epics_url(project), {"name": "Checkout"}, format="json")
        second = session_client.post(epics_url(other_project), {"name": "Billing"}, format="json")

        assert first.status_code == status.HTTP_201_CREATED, first.data
        assert second.status_code == status.HTTP_201_CREATED, second.data
        epic_type = IssueType.objects.get(workspace=workspace, is_epic=True)
        assert Issue.objects.get(pk=first.data["id"]).type == epic_type
        assert Issue.objects.get(pk=second.data["id"]).type == epic_type
        assert set(ProjectIssueType.objects.filter(issue_type=epic_type).values_list("project_id", flat=True)) == {
            project.id,
            other_project.id,
        }

    def test_list_retrieve_update_and_delete(self, session_client, project):
        epic = make_epic(project, "Checkout")
        make_work_item(project, "Not an epic")

        listed = session_client.get(epics_url(project))
        detail = session_client.get(epics_url(project, f"{epic.id}/"))
        updated = session_client.patch(epics_url(project, f"{epic.id}/"), {"name": "Checkout v2"}, format="json")

        assert listed.status_code == status.HTTP_200_OK
        assert listed_ids(listed) == {str(epic.id)}
        assert detail.status_code == status.HTTP_200_OK
        assert detail.data["is_epic"] is True
        assert updated.status_code == status.HTTP_204_NO_CONTENT
        epic.refresh_from_db()
        assert epic.name == "Checkout v2"

        deleted = session_client.delete(epics_url(project, f"{epic.id}/"))
        assert deleted.status_code == status.HTTP_204_NO_CONTENT
        assert not Issue.objects.filter(pk=epic.id).exists()

    def test_deleting_an_epic_keeps_its_work_items(self, session_client, project):
        epic = make_epic(project)
        work_item = make_work_item(project, parent=epic)

        response = session_client.delete(epics_url(project, f"{epic.id}/"))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        work_item = Issue.objects.get(pk=work_item.id)
        assert work_item.parent_id is None

    def test_epic_endpoints_do_not_serve_work_items(self, session_client, project):
        work_item = make_work_item(project)
        url = epics_url(project, f"{work_item.id}/")

        assert session_client.get(url).status_code == status.HTTP_404_NOT_FOUND
        assert session_client.patch(url, {"name": "x"}, format="json").status_code == status.HTTP_404_NOT_FOUND
        assert session_client.delete(url).status_code == status.HTTP_404_NOT_FOUND
        assert Issue.objects.filter(pk=work_item.id).exists()

    def test_epic_cannot_have_a_parent(self, session_client, project):
        work_item = make_work_item(project)
        other_epic = make_epic(project, "Other")
        epic = make_epic(project)

        created = session_client.post(epics_url(project), {"name": "Nested", "parent_id": str(other_epic.id)})
        under_epic = session_client.patch(
            epics_url(project, f"{epic.id}/"), {"parent_id": str(other_epic.id)}, format="json"
        )
        under_work_item = session_client.patch(
            epics_url(project, f"{epic.id}/"), {"parent_id": str(work_item.id)}, format="json"
        )

        assert created.status_code == status.HTTP_400_BAD_REQUEST
        assert under_epic.status_code == status.HTTP_400_BAD_REQUEST
        assert under_work_item.status_code == status.HTTP_400_BAD_REQUEST
        epic.refresh_from_db()
        assert epic.parent_id is None

    def test_type_cannot_be_set_through_the_work_item_endpoints(self, session_client, project):
        epic_type = get_or_create_epic_type(project)
        work_item = make_work_item(project)

        created = session_client.post(issues_url(project), {"name": "Sneaky", "type": str(epic_type.id)})
        session_client.patch(issues_url(project, f"{work_item.id}/"), {"type": str(epic_type.id)}, format="json")

        assert created.status_code == status.HTTP_201_CREATED
        assert Issue.objects.get(pk=created.data["id"]).type_id is None
        work_item.refresh_from_db()
        assert work_item.type_id is None


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicsAreNotWorkItems:
    def test_issue_objects_excludes_only_epics(self, project):
        epic = make_epic(project)
        untyped = make_work_item(project)
        typed = make_work_item(project, type=IssueType.objects.create(workspace=project.workspace, name="Bug"))

        ids = set(Issue.issue_objects.filter(project=project).values_list("id", flat=True))

        assert ids == {untyped.id, typed.id}
        assert epic.id not in ids

    def test_work_item_list_search_and_detail_list_leave_epics_out(self, session_client, project):
        epic = make_epic(project, "Shared name")
        work_item = make_work_item(project, "Shared name")
        base = f"/api/workspaces/{project.workspace.slug}/projects/{project.id}"

        work_items = session_client.get(issues_url(project))
        work_items_detail = session_client.get(f"{base}/issues-detail/")
        search = session_client.get(f"{base}/search-issues/", {"search": "Shared"})
        epics_detail = session_client.get(f"{base}/epics-detail/")

        assert listed_ids(work_items) == {str(work_item.id)}
        assert listed_ids(work_items_detail) == {str(work_item.id)}
        assert {str(row["id"]) for row in search.json()} == {str(work_item.id)}
        assert listed_ids(epics_detail) == {str(epic.id)}

    def test_work_item_endpoints_cannot_edit_an_epic(self, session_client, project):
        epic = make_epic(project)

        response = session_client.patch(issues_url(project, f"{epic.id}/"), {"name": "x"}, format="json")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_epic_cannot_be_added_to_a_cycle(self, session_client, workspace, project, create_user):
        epic = make_epic(project)
        work_item = make_work_item(project)
        cycle = Cycle.objects.create(name="Sprint", project=project, workspace=workspace, owned_by=create_user)
        url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/cycles/{cycle.id}/cycle-issues/"

        response = session_client.post(url, {"issues": [str(epic.id), str(work_item.id)]}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not CycleIssue.objects.filter(cycle=cycle).exists()

    def test_epic_cannot_be_added_under_a_work_item(self, session_client, project):
        parent = make_work_item(project)
        epic = make_epic(project)

        response = session_client.post(
            issues_url(project, f"{parent.id}/sub-issues/"), {"sub_issue_ids": [str(epic.id)]}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        epic.refresh_from_db()
        assert epic.parent_id is None


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicWorkItems:
    def test_add_list_and_remove_work_items(self, session_client, project):
        epic = make_epic(project)
        first, second = make_work_item(project, "First"), make_work_item(project, "Second")
        url = epics_url(project, f"{epic.id}/issues/")

        added = session_client.post(url, {"sub_issue_ids": [str(first.id), str(second.id)]}, format="json")
        listed = session_client.get(url)
        removed = session_client.patch(issues_url(project, f"{first.id}/"), {"parent_id": None}, format="json")

        assert added.status_code == status.HTTP_200_OK, added.data
        assert {str(row["id"]) for row in added.data["sub_issues"]} == {str(first.id), str(second.id)}
        assert {str(row["id"]) for row in listed.data["sub_issues"]} == {str(first.id), str(second.id)}
        assert removed.status_code == status.HTTP_204_NO_CONTENT
        assert set(Issue.objects.filter(parent=epic).values_list("id", flat=True)) == {second.id}

    def test_work_item_can_join_an_epic_through_its_parent(self, session_client, project):
        epic = make_epic(project)
        work_item = make_work_item(project)

        response = session_client.patch(
            issues_url(project, f"{work_item.id}/"), {"parent_id": str(epic.id)}, format="json"
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        work_item.refresh_from_db()
        assert work_item.parent_id == epic.id

    def test_rejects_epics_and_foreign_or_malformed_ids(self, session_client, project, other_project, create_user):
        epic = make_epic(project)
        own = make_work_item(project)
        other_epic = make_epic(project, "Other epic")
        foreign = make_work_item(other_project)
        other_workspace = Workspace.objects.create(name="Elsewhere", owner=create_user, slug="elsewhere")
        elsewhere_project = Project.objects.create(name="Far", identifier="FAR", workspace=other_workspace)
        elsewhere = make_work_item(elsewhere_project)
        url = epics_url(project, f"{epic.id}/issues/")

        for ids in ([str(other_epic.id)], [str(epic.id)], [str(own.id), str(foreign.id)], [str(elsewhere.id)], ["x"]):
            response = session_client.post(url, {"sub_issue_ids": ids}, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST, (ids, response.data)

        assert not Issue.objects.filter(parent=epic).exists()
        assert Issue.objects.get(pk=other_epic.id).parent_id is None

    def test_epic_from_another_project_is_not_found(self, session_client, project, other_project):
        foreign_epic = make_epic(other_project)
        own = make_work_item(project)

        assert session_client.get(epics_url(project, f"{foreign_epic.id}/")).status_code == 404
        assert session_client.get(epics_url(project, f"{foreign_epic.id}/issues/")).status_code == 404
        assert session_client.get(epics_url(project, f"{foreign_epic.id}/progress/")).status_code == 404
        response = session_client.post(
            epics_url(project, f"{foreign_epic.id}/issues/"), {"sub_issue_ids": [str(own.id)]}, format="json"
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        joined = session_client.patch(
            issues_url(project, f"{own.id}/"), {"parent_id": str(foreign_epic.id)}, format="json"
        )
        assert joined.status_code == status.HTTP_400_BAD_REQUEST
        assert Issue.objects.get(pk=own.id).parent_id is None


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicProgress:
    def test_counts_work_items_and_points(self, session_client, project, states):
        estimate = Estimate.objects.create(name="Points", type="points", project=project)
        points = {
            value: EstimatePoint.objects.create(estimate=estimate, project=project, key=key, value=value)
            for key, value in enumerate(["1", "3", "5"])
        }
        epic = make_epic(project)
        empty = make_epic(project, "Empty")
        make_work_item(project, parent=epic, state=states["completed"], estimate_point=points["3"])
        make_work_item(project, parent=epic, state=states["completed"], estimate_point=points["1"])
        make_work_item(project, parent=epic, state=states["started"], estimate_point=points["5"])
        make_work_item(project, parent=epic, state=states["cancelled"])
        # archived and draft work items are not part of the plan
        make_work_item(project, parent=epic, state=states["completed"], archived_at=timezone.now())
        make_work_item(project, parent=epic, state=states["completed"], is_draft=True)

        single = session_client.get(epics_url(project, f"{epic.id}/progress/"))
        everything = session_client.get(epics_url(project, "progress/"))

        assert single.status_code == status.HTTP_200_OK
        assert single.data == {
            "epic_id": str(epic.id),
            "total_work_items": 4,
            "completed_work_items": 2,
            "cancelled_work_items": 1,
            "total_estimate_points": 9,
            "completed_estimate_points": 4,
        }
        by_epic = {row["epic_id"]: row for row in everything.data}
        assert by_epic[str(epic.id)] == single.data
        assert by_epic[str(empty.id)]["total_work_items"] == 0
        assert by_epic[str(empty.id)]["completed_estimate_points"] == 0


@pytest.mark.contract
@pytest.mark.django_db
class TestEpicPermissions:
    def test_member_can_write_and_guest_follows_work_item_rules(self, workspace, project, create_user):
        member = client_for(add_member(workspace, project, role=15))
        guest_user = add_member(workspace, project, role=5)
        guest = client_for(guest_user)
        admins_epic = make_epic(project, "Admin's", author=create_user)
        guests_epic = make_epic(project, "Guest's", author=guest_user)

        created = member.post(epics_url(project), {"name": "By member"}, format="json")
        assert created.status_code == status.HTTP_201_CREATED
        assert member.patch(epics_url(project, f"{admins_epic.id}/"), {"name": "x"}, format="json").status_code == 204

        assert guest.post(epics_url(project), {"name": "By guest"}).status_code == 403
        assert guest.patch(epics_url(project, f"{admins_epic.id}/"), {"name": "x"}, format="json").status_code == 403
        assert guest.delete(epics_url(project, f"{admins_epic.id}/")).status_code == 403
        # like work items, the creator may still edit their own
        assert guest.patch(epics_url(project, f"{guests_epic.id}/"), {"name": "x"}, format="json").status_code == 204
        # project hides other people's work from guests (guest_view_all_features is off)
        assert listed_ids(guest.get(epics_url(project))) == {str(guests_epic.id)}
        assert guest.get(epics_url(project, f"{admins_epic.id}/")).status_code == 403
        assert guest.get(epics_url(project, f"{guests_epic.id}/")).status_code == 200
        assert guest.get(epics_url(project, f"{admins_epic.id}/progress/")).status_code == 403
        assert guest.get(epics_url(project, f"{admins_epic.id}/issues/")).status_code == 403
        work_item = make_work_item(project, author=guest_user)
        added = guest.post(
            epics_url(project, f"{guests_epic.id}/issues/"), {"sub_issue_ids": [str(work_item.id)]}, format="json"
        )
        assert added.status_code == 403

    def test_member_cannot_delete_someone_elses_epic(self, workspace, project, create_user):
        member = client_for(add_member(workspace, project, role=15))
        epic = make_epic(project, author=create_user)

        assert member.delete(epics_url(project, f"{epic.id}/")).status_code == status.HTTP_403_FORBIDDEN

    def test_non_member_is_refused(self, workspace, project):
        epic = make_epic(project)
        uid = uuid4().hex[:8]
        outsider_user = User.objects.create(email=f"{uid}@plane.so", username=f"outsider_{uid}")
        WorkspaceMember.objects.create(workspace=workspace, member=outsider_user, role=15)
        outsider = client_for(outsider_user)

        for response in (
            outsider.get(epics_url(project)),
            outsider.post(epics_url(project), {"name": "x"}),
            outsider.get(epics_url(project, f"{epic.id}/")),
            outsider.get(epics_url(project, f"{epic.id}/issues/")),
            outsider.get(epics_url(project, "progress/")),
        ):
            assert response.status_code == status.HTTP_403_FORBIDDEN
