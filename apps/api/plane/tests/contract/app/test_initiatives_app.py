# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace initiatives: CRUD, project and epic links, roll-up progress and who sees what."""

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    Estimate,
    EstimatePoint,
    Initiative,
    InitiativeEpic,
    InitiativeProject,
    Issue,
    IssueType,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)

pytestmark = [pytest.mark.contract, pytest.mark.django_db]


def make_project(workspace, user, identifier, role=20):
    project = Project.objects.create(name=identifier.title(), identifier=identifier, workspace=workspace)
    if user is not None:
        ProjectMember.objects.create(project=project, member=user, role=role, is_active=True)
    return project


def make_states(project):
    return {
        group: State.objects.create(name=group, project=project, workspace=project.workspace, group=group)
        for group in ("backlog", "started", "completed", "triage")
    }


def make_epic_type(workspace):
    return IssueType.objects.create(workspace=workspace, name="Epic", is_epic=True)


def make_issue(project, state, name="Work item", **extra):
    return Issue.objects.create(name=name, project=project, workspace=project.workspace, state=state, **extra)


def make_user(workspace, role, name):
    user = User.objects.create(email=f"{name}@plane.so", username=name)
    if role is not None:
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    return user


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def base(workspace):
    return f"/api/workspaces/{workspace.slug}/initiatives/"


def detail(workspace, initiative):
    return f"{base(workspace)}{initiative.id}/"


def projects_url(workspace, initiative, project=None):
    return f"{detail(workspace, initiative)}projects/" + (f"{project.id}/" if project else "")


def epics_url(workspace, initiative, epic=None):
    return f"{detail(workspace, initiative)}epics/" + (f"{epic.id}/" if epic else "")


@pytest.fixture
def project(workspace, create_user):
    return make_project(workspace, create_user, "ALPHA")


@pytest.fixture
def states(project):
    return make_states(project)


@pytest.fixture
def epic_type(workspace):
    return make_epic_type(workspace)


@pytest.fixture
def epic(project, states, epic_type):
    return make_issue(project, states["started"], name="Checkout revamp", type=epic_type)


@pytest.fixture
def initiative(workspace, create_user):
    return Initiative.objects.create(workspace=workspace, name="Grow revenue", created_by=create_user)


class TestInitiativeCrud:
    def test_create_returns_fields_and_empty_progress(self, session_client, workspace, create_user):
        response = session_client.post(
            base(workspace),
            {
                "name": "  Grow revenue  ",
                "description": "Double paid workspaces",
                "lead_id": str(create_user.id),
                "start_date": "2027-01-01",
                "target_date": "2027-06-30",
            },
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["name"] == "Grow revenue"
        assert data["status"] == "planned"
        assert data["lead_id"] == str(create_user.id)
        assert data["workspace"] == str(workspace.id)
        assert data["project_ids"] == [] and data["epic_ids"] == []
        assert data["progress"] == {
            "total_work_items": 0,
            "completed_work_items": 0,
            "total_estimate_points": 0,
            "completed_estimate_points": 0,
        }
        assert Initiative.objects.get(pk=data["id"]).created_by == create_user

    def test_list_retrieve_update_delete(self, session_client, workspace, initiative, mock_celery):
        other = Initiative.objects.create(workspace=workspace, name="Cut churn", status="active")

        listed = session_client.get(base(workspace)).json()
        assert {i["name"] for i in listed} == {"Grow revenue", "Cut churn"}
        active = session_client.get(base(workspace) + "?status=active").json()
        assert [i["id"] for i in active] == [str(other.id)]

        assert session_client.get(detail(workspace, initiative)).json()["name"] == "Grow revenue"

        response = session_client.patch(
            detail(workspace, initiative), {"status": "paused", "description": "On hold"}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert (response.json()["status"], response.json()["description"]) == ("paused", "On hold")

        assert session_client.delete(detail(workspace, initiative)).status_code == status.HTTP_204_NO_CONTENT
        assert session_client.get(detail(workspace, initiative)).status_code == status.HTTP_404_NOT_FOUND
        assert [i["id"] for i in session_client.get(base(workspace)).json()] == [str(other.id)]
        # soft-deleted, not removed
        assert Initiative.all_objects.filter(pk=initiative.pk, deleted_at__isnull=False).exists()

    @pytest.mark.parametrize(
        "body, field",
        [
            ({"name": "   "}, "name"),
            ({"name": "X", "start_date": "2027-02-01", "target_date": "2027-01-01"}, "target_date"),
            ({"name": "X", "status": "cancelled"}, "status"),
        ],
    )
    def test_create_validation(self, session_client, workspace, body, field):
        response = session_client.post(base(workspace), body, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert field in response.json()

    def test_patch_checks_dates_against_stored_values(self, session_client, workspace, initiative):
        initiative.start_date = "2027-03-01"
        initiative.save()

        response = session_client.patch(detail(workspace, initiative), {"target_date": "2027-02-01"}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_lead_must_be_admin_or_member_of_the_workspace(self, session_client, workspace, initiative):
        guest = make_user(workspace, 5, "lead_guest")
        outsider = make_user(workspace, None, "lead_outsider")
        member = make_user(workspace, 15, "lead_member")

        for user in (guest, outsider):
            response = session_client.patch(detail(workspace, initiative), {"lead_id": str(user.id)}, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST
        response = session_client.patch(detail(workspace, initiative), {"lead_id": str(member.id)}, format="json")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["lead_id"] == str(member.id)

    def test_initiatives_of_other_workspaces_are_out_of_reach(self, session_client, workspace, create_user):
        other_workspace = Workspace.objects.create(name="Other", owner=create_user, slug="other-ws")
        WorkspaceMember.objects.create(workspace=other_workspace, member=create_user, role=20)
        foreign = Initiative.objects.create(workspace=other_workspace, name="Foreign")

        assert session_client.get(detail(workspace, foreign)).status_code == status.HTTP_404_NOT_FOUND
        assert session_client.patch(detail(workspace, foreign), {"name": "x"}, format="json").status_code == 404
        assert session_client.delete(detail(workspace, foreign)).status_code == 404
        assert session_client.get(projects_url(workspace, foreign)).status_code == 404
        assert session_client.get(base(workspace)).json() == []


class TestRoles:
    def test_member_can_create_edit_and_delete_own(self, workspace, initiative, mock_celery):
        member = client_for(make_user(workspace, 15, "member"))

        created = member.post(base(workspace), {"name": "Member goal"}, format="json")
        assert created.status_code == status.HTTP_201_CREATED
        assert member.get(base(workspace)).status_code == status.HTTP_200_OK
        assert member.patch(detail(workspace, initiative), {"status": "active"}, format="json").status_code == 200
        # someone else's initiative: only an admin may delete it
        assert member.delete(detail(workspace, initiative)).status_code == status.HTTP_403_FORBIDDEN
        own = Initiative.objects.get(pk=created.json()["id"])
        assert member.delete(detail(workspace, own)).status_code == status.HTTP_204_NO_CONTENT

    def test_admin_can_delete_any(self, session_client, workspace, mock_celery):
        member = make_user(workspace, 15, "creator")
        initiative = Initiative.objects.create(workspace=workspace, name="Theirs", created_by=member)

        assert session_client.delete(detail(workspace, initiative)).status_code == status.HTTP_204_NO_CONTENT

    def test_creator_demoted_to_guest_cannot_delete(self, workspace):
        user = make_user(workspace, 5, "demoted")
        initiative = Initiative.objects.create(workspace=workspace, name="Mine", created_by=user)

        assert client_for(user).delete(detail(workspace, initiative)).status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.parametrize("role", [5, None], ids=["guest", "non_member"])
    def test_guest_and_non_member_are_refused(self, workspace, initiative, project, epic, role):
        client = client_for(make_user(workspace, role, f"user_{role}"))

        requests = [
            client.get(base(workspace)),
            client.post(base(workspace), {"name": "x"}, format="json"),
            client.get(detail(workspace, initiative)),
            client.patch(detail(workspace, initiative), {"name": "x"}, format="json"),
            client.delete(detail(workspace, initiative)),
            client.get(projects_url(workspace, initiative)),
            client.post(projects_url(workspace, initiative), {"project_id": str(project.id)}, format="json"),
            client.get(epics_url(workspace, initiative)),
            client.post(epics_url(workspace, initiative), {"epic_id": str(epic.id)}, format="json"),
            client.get(epics_url(workspace, initiative) + "search/"),
        ]

        assert [r.status_code for r in requests] == [status.HTTP_403_FORBIDDEN] * len(requests)
        assert Initiative.objects.filter(workspace=workspace).count() == 1


class TestProjectLinks:
    def test_link_list_unlink_and_relink(self, session_client, workspace, initiative, project, mock_celery):
        url = projects_url(workspace, initiative)

        first = session_client.post(url, {"project_id": str(project.id)}, format="json")
        assert first.status_code == status.HTTP_201_CREATED
        assert first.json()["identifier"] == "ALPHA"
        # linking again is a no-op
        assert session_client.post(url, {"project_id": str(project.id)}, format="json").status_code == 200
        assert [p["id"] for p in session_client.get(url).json()] == [str(project.id)]
        assert session_client.get(detail(workspace, initiative)).json()["project_ids"] == [str(project.id)]

        assert session_client.delete(projects_url(workspace, initiative, project)).status_code == 204
        assert session_client.get(url).json() == []
        assert session_client.get(detail(workspace, initiative)).json()["project_ids"] == []
        assert session_client.delete(projects_url(workspace, initiative, project)).status_code == 404

        # the soft-deleted link does not block linking again
        assert session_client.post(url, {"project_id": str(project.id)}, format="json").status_code == 201
        assert InitiativeProject.objects.filter(initiative=initiative).count() == 1
        assert InitiativeProject.all_objects.filter(initiative=initiative).count() == 2

    def test_rejects_projects_of_other_workspaces_unknown_or_not_joined(
        self, session_client, workspace, initiative, create_user
    ):
        other_workspace = Workspace.objects.create(name="Other", owner=create_user, slug="other-ws")
        foreign = make_project(other_workspace, create_user, "FOREIGN")
        not_joined = make_project(workspace, None, "CLOSED")
        as_guest = make_project(workspace, create_user, "GUESTED", role=5)

        for project_id in (foreign.id, not_joined.id, as_guest.id, "not-a-uuid", None):
            response = session_client.post(
                projects_url(workspace, initiative),
                {"project_id": str(project_id) if project_id else None},
                format="json",
            )
            assert response.status_code == status.HTTP_400_BAD_REQUEST, project_id
        assert not InitiativeProject.all_objects.exists()

    def test_soft_deleted_project_disappears(self, session_client, workspace, initiative, project, mock_celery):
        InitiativeProject.objects.create(initiative=initiative, project=project, workspace=workspace)
        # the background cascade is mocked: the link itself stays live
        project.delete()

        assert session_client.get(projects_url(workspace, initiative)).json() == []
        assert session_client.get(detail(workspace, initiative)).json()["project_ids"] == []


class TestEpicLinks:
    def test_link_list_unlink_and_relink(self, session_client, workspace, initiative, epic, mock_celery):
        url = epics_url(workspace, initiative)

        response = session_client.post(url, {"epic_id": str(epic.id)}, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["name"] == "Checkout revamp"
        assert response.json()["project_identifier"] == "ALPHA"
        assert session_client.post(url, {"epic_id": str(epic.id)}, format="json").status_code == 200
        assert [e["id"] for e in session_client.get(url).json()] == [str(epic.id)]
        assert session_client.get(detail(workspace, initiative)).json()["epic_ids"] == [str(epic.id)]

        assert session_client.delete(epics_url(workspace, initiative, epic)).status_code == 204
        assert session_client.get(url).json() == []
        assert session_client.post(url, {"epic_id": str(epic.id)}, format="json").status_code == 201
        assert InitiativeEpic.objects.filter(initiative=initiative).count() == 1

    def test_rejects_work_items_that_are_not_epics(self, session_client, workspace, initiative, project, states):
        plain = make_issue(project, states["started"])
        story_type = IssueType.objects.create(workspace=workspace, name="Story", is_epic=False)
        story = make_issue(project, states["started"], type=story_type)

        for issue in (plain, story):
            response = session_client.post(epics_url(workspace, initiative), {"epic_id": str(issue.id)}, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST
            assert response.json() == {"epic_id": "Only epics can be linked to an initiative."}
        assert not InitiativeEpic.all_objects.exists()

    def test_rejects_epics_of_other_workspaces_or_projects_not_joined(
        self, session_client, workspace, initiative, create_user
    ):
        other_workspace = Workspace.objects.create(name="Other", owner=create_user, slug="other-ws")
        WorkspaceMember.objects.create(workspace=other_workspace, member=create_user, role=20)
        foreign_project = make_project(other_workspace, create_user, "FOREIGN")
        foreign_epic = make_issue(
            foreign_project, make_states(foreign_project)["started"], type=make_epic_type(other_workspace)
        )
        closed = make_project(workspace, None, "CLOSED")
        closed_epic = make_issue(closed, make_states(closed)["started"], type=make_epic_type(workspace))

        for epic in (foreign_epic, closed_epic):
            response = session_client.post(epics_url(workspace, initiative), {"epic_id": str(epic.id)}, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST
            assert "epic_id" in response.json()
        assert not InitiativeEpic.all_objects.exists()

    def test_soft_deleted_epic_disappears(self, session_client, workspace, initiative, epic, states, mock_celery):
        make_issue(epic.project, states["completed"], parent=epic)
        InitiativeEpic.objects.create(initiative=initiative, epic=epic, workspace=workspace)
        epic.delete()

        assert session_client.get(epics_url(workspace, initiative)).json() == []
        data = session_client.get(detail(workspace, initiative)).json()
        assert data["epic_ids"] == []
        assert data["progress"]["total_work_items"] == 0

    def test_search_lists_linkable_epics(self, session_client, workspace, initiative, project, states, epic_type):
        linked = make_issue(project, states["started"], name="Linked epic", type=epic_type)
        InitiativeEpic.objects.create(initiative=initiative, epic=linked, workspace=workspace)
        free = make_issue(project, states["started"], name="Billing epic", type=epic_type)
        make_issue(project, states["started"], name="Billing task")
        closed = make_project(workspace, None, "CLOSED")
        make_issue(closed, make_states(closed)["started"], name="Billing secret", type=epic_type)
        url = epics_url(workspace, initiative) + "search/"

        assert [e["id"] for e in session_client.get(url).json()] == [str(free.id)]
        assert [e["id"] for e in session_client.get(url + "?search=billing").json()] == [str(free.id)]
        assert [e["id"] for e in session_client.get(url + f"?search=alpha-{free.sequence_id}").json()] == [str(free.id)]
        assert session_client.get(url + "?search=nothing").json() == []
        assert session_client.get(url + f"?project_id={closed.id}").json() == []
        assert session_client.get(url + "?project_id=nope").status_code == status.HTTP_400_BAD_REQUEST


class TestProgress:
    @pytest.fixture
    def points(self, project):
        estimate = Estimate.objects.create(name="Points", type="points", project=project)
        return {
            value: EstimatePoint.objects.create(estimate=estimate, project=project, key=key, value=value)
            for key, value in enumerate(["1", "3", "5"])
        }

    def test_rolls_up_work_items_and_points_of_linked_epics(
        self, session_client, workspace, initiative, project, states, epic_type, points, mock_celery
    ):
        checkout = make_issue(project, states["started"], name="Checkout", type=epic_type)
        search = make_issue(project, states["started"], name="Search", type=epic_type)
        unlinked = make_issue(project, states["started"], name="Unlinked", type=epic_type)
        for epic in (checkout, search):
            InitiativeEpic.objects.create(initiative=initiative, epic=epic, workspace=workspace)

        make_issue(project, states["completed"], parent=checkout, estimate_point=points["3"])
        make_issue(
            project, states["completed"], parent=checkout, estimate_point=points["5"], archived_at=timezone.now()
        )
        make_issue(project, states["started"], parent=checkout, estimate_point=points["1"])
        # never accepted, or removed: not counted
        make_issue(project, states["completed"], parent=checkout, is_draft=True)
        make_issue(project, states["triage"], parent=checkout)
        make_issue(project, states["completed"], parent=checkout).delete()
        make_issue(project, states["backlog"], parent=search)
        make_issue(project, states["completed"], parent=unlinked)
        # a grandchild is not an epic work item
        child = make_issue(project, states["backlog"], parent=search)
        make_issue(project, states["completed"], parent=child)
        InitiativeProject.objects.create(initiative=initiative, project=project, workspace=workspace)

        data = session_client.get(detail(workspace, initiative)).json()
        assert data["progress"] == {
            "total_work_items": 5,
            "completed_work_items": 2,
            "total_estimate_points": 9,
            "completed_estimate_points": 8,
        }
        listed = session_client.get(base(workspace)).json()[0]
        assert listed["progress"] == data["progress"]

        epics = {e["name"]: e["progress"] for e in session_client.get(epics_url(workspace, initiative)).json()}
        assert (epics["Checkout"]["total_work_items"], epics["Checkout"]["completed_work_items"]) == (3, 2)
        assert (epics["Search"]["total_work_items"], epics["Search"]["completed_work_items"]) == (2, 0)

        (linked_project,) = session_client.get(projects_url(workspace, initiative)).json()
        assert linked_project["progress"] == data["progress"]

        # unlinking an epic takes its work items out of the roll-up
        session_client.delete(epics_url(workspace, initiative, checkout))
        progress = session_client.get(detail(workspace, initiative)).json()["progress"]
        assert (progress["total_work_items"], progress["completed_work_items"]) == (2, 0)


class TestVisibility:
    def test_members_only_see_links_of_their_projects(
        self, workspace, initiative, project, states, epic_type, create_user
    ):
        member = make_user(workspace, 15, "viewer")
        ProjectMember.objects.create(project=project, member=member, role=15, is_active=True)
        shared_epic = make_issue(project, states["started"], name="Shared", type=epic_type)
        make_issue(project, states["completed"], parent=shared_epic)

        closed = make_project(workspace, create_user, "CLOSED")
        closed_states = make_states(closed)
        secret_epic = make_issue(closed, closed_states["started"], name="Secret", type=epic_type)
        make_issue(closed, closed_states["started"], parent=secret_epic)

        for linked_project in (project, closed):
            InitiativeProject.objects.create(initiative=initiative, project=linked_project, workspace=workspace)
        for linked_epic in (shared_epic, secret_epic):
            InitiativeEpic.objects.create(initiative=initiative, epic=linked_epic, workspace=workspace)
        client = client_for(member)

        data = client.get(detail(workspace, initiative)).json()
        assert data["project_ids"] == [str(project.id)]
        assert data["epic_ids"] == [str(shared_epic.id)]
        # progress measures the whole goal, counts only
        assert (data["progress"]["total_work_items"], data["progress"]["completed_work_items"]) == (2, 1)
        assert [p["id"] for p in client.get(projects_url(workspace, initiative)).json()] == [str(project.id)]
        assert [e["id"] for e in client.get(epics_url(workspace, initiative)).json()] == [str(shared_epic.id)]
        # and they cannot unlink what they cannot see
        assert client.delete(projects_url(workspace, initiative, closed)).status_code == 404
        assert client.delete(epics_url(workspace, initiative, secret_epic)).status_code == 404
        assert InitiativeProject.objects.filter(initiative=initiative).count() == 2
        assert InitiativeEpic.objects.filter(initiative=initiative).count() == 2

    def test_project_guest_sees_but_cannot_link_or_unlink(self, workspace, initiative, project, epic):
        member = make_user(workspace, 15, "project_guest")
        ProjectMember.objects.create(project=project, member=member, role=5, is_active=True)
        project.guest_view_all_features = True
        project.save()
        InitiativeProject.objects.create(initiative=initiative, project=project, workspace=workspace)
        InitiativeEpic.objects.create(initiative=initiative, epic=epic, workspace=workspace)
        client = client_for(member)

        assert [p["id"] for p in client.get(projects_url(workspace, initiative)).json()] == [str(project.id)]
        assert [e["id"] for e in client.get(epics_url(workspace, initiative)).json()] == [str(epic.id)]
        assert client.delete(projects_url(workspace, initiative, project)).status_code == 404
        assert client.delete(epics_url(workspace, initiative, epic)).status_code == 404
        assert client.get(epics_url(workspace, initiative) + "search/").json() == []

    def test_restricted_project_guest_does_not_see_others_epics(self, workspace, initiative, project, epic):
        member = make_user(workspace, 15, "restricted_guest")
        ProjectMember.objects.create(project=project, member=member, role=5, is_active=True)
        project.guest_view_all_features = False
        project.save()
        InitiativeEpic.objects.create(initiative=initiative, epic=epic, workspace=workspace)

        assert client_for(member).get(epics_url(workspace, initiative)).json() == []
