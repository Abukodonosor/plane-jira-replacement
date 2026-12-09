# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    Issue,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Velocity", identifier="VEL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def states(project, workspace):
    return {
        group: State.objects.create(name=group, project=project, workspace=workspace, group=group)
        for group in ("backlog", "started", "completed", "triage")
    }


@pytest.fixture
def points(project):
    estimate = Estimate.objects.create(name="Points", type="points", project=project)
    return {
        value: EstimatePoint.objects.create(estimate=estimate, project=project, key=key, value=value)
        for key, value in enumerate(["1", "3", "5"])
    }


def make_cycle(project, workspace, user, name, days_ago, length=14, **extra):
    end = timezone.now() - timedelta(days=days_ago)
    return Cycle.objects.create(
        name=name,
        project=project,
        workspace=workspace,
        owned_by=user,
        start_date=end - timedelta(days=length),
        end_date=end,
        **extra,
    )


def add_issue(cycle, state, estimate_point=None, **extra):
    issue = Issue.objects.create(
        name="Work item",
        project=cycle.project,
        workspace=cycle.workspace,
        state=state,
        estimate_point=estimate_point,
        **extra,
    )
    CycleIssue.objects.create(issue=issue, cycle=cycle, project=cycle.project, workspace=cycle.workspace)
    return issue


def url(workspace, project, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"/api/workspaces/{workspace.slug}/projects/{project.id}/cycles/velocity/" + (f"?{query}" if query else "")


@pytest.mark.contract
class TestCycleVelocity:
    @pytest.mark.django_db
    def test_counts_completed_cycles_oldest_first(
        self, session_client, workspace, project, states, points, create_user
    ):
        older = make_cycle(project, workspace, create_user, "Sprint 1", days_ago=20)
        newer = make_cycle(project, workspace, create_user, "Sprint 2", days_ago=5)
        add_issue(older, states["completed"], points["3"])
        add_issue(older, states["completed"], points["5"])
        add_issue(older, states["started"], points["1"])
        add_issue(newer, states["completed"], points["1"])
        # running and unscheduled cycles have no velocity yet
        running = make_cycle(project, workspace, create_user, "Now", days_ago=-3)
        add_issue(running, states["completed"], points["5"])
        Cycle.objects.create(name="Draft", project=project, workspace=workspace, owned_by=create_user)

        response = session_client.get(url(workspace, project))

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert [c["name"] for c in data["cycles"]] == ["Sprint 1", "Sprint 2"]
        first, second = data["cycles"]
        assert (first["committed_work_items"], first["completed_work_items"]) == (3, 2)
        assert first["completed_estimate_points"] == 8
        assert (second["committed_work_items"], second["completed_work_items"]) == (1, 1)
        assert second["completed_estimate_points"] == 1
        assert data["average_completed_work_items"] == 1.5
        assert data["average_completed_estimate_points"] == 4.5

    @pytest.mark.django_db
    def test_snapshot_keeps_committed_work_after_transfer(
        self, session_client, workspace, project, states, create_user
    ):
        # Only the finished item is left in the cycle; the transfer recorded that 4 were committed.
        cycle = make_cycle(
            project,
            workspace,
            create_user,
            "Transferred",
            days_ago=3,
            progress_snapshot={"total_issues": 4, "completed_issues": 1},
        )
        add_issue(cycle, states["completed"])

        cycle_data = session_client.get(url(workspace, project)).json()["cycles"][0]

        assert (cycle_data["committed_work_items"], cycle_data["completed_work_items"]) == (4, 1)

    @pytest.mark.django_db
    def test_archived_work_still_counts_but_drafts_triage_and_removed_do_not(
        self, session_client, workspace, project, states, create_user
    ):
        cycle = make_cycle(project, workspace, create_user, "Sprint", days_ago=3)
        add_issue(cycle, states["completed"], archived_at=timezone.now())
        add_issue(cycle, states["completed"], is_draft=True)
        add_issue(cycle, states["triage"])
        add_issue(cycle, states["completed"]).delete()
        removed = add_issue(cycle, states["completed"])
        CycleIssue.objects.get(issue=removed).delete()

        cycle_data = session_client.get(url(workspace, project)).json()["cycles"][0]

        assert (cycle_data["committed_work_items"], cycle_data["completed_work_items"]) == (1, 1)

    @pytest.mark.django_db
    def test_limits_to_most_recent_cycles(self, session_client, workspace, project, create_user):
        for days_ago in (40, 30, 20, 10):
            make_cycle(project, workspace, create_user, f"Ended {days_ago}d ago", days_ago=days_ago)

        data = session_client.get(url(workspace, project, cycles=2)).json()

        assert [c["name"] for c in data["cycles"]] == ["Ended 20d ago", "Ended 10d ago"]

    @pytest.mark.django_db
    def test_no_completed_cycles(self, session_client, workspace, project):
        data = session_client.get(url(workspace, project)).json()

        assert data == {"cycles": [], "average_completed_work_items": 0, "average_completed_estimate_points": 0}

    @pytest.mark.django_db
    @pytest.mark.parametrize("value", ["abc", "0", "25"])
    def test_rejects_bad_cycle_count(self, session_client, workspace, project, value):
        response = session_client.get(url(workspace, project, cycles=value))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_ignores_other_projects(self, session_client, workspace, project, states, create_user):
        other = Project.objects.create(name="Other", identifier="OTH", workspace=workspace, created_by=create_user)
        other_cycle = make_cycle(other, workspace, create_user, "Other sprint", days_ago=3)
        # a work item of this project put into the other project's cycle must not leak in
        add_issue(other_cycle, states["completed"])

        data = session_client.get(url(workspace, project)).json()

        assert data["cycles"] == []

    @pytest.mark.django_db
    def test_guest_and_non_member_are_refused(self, api_client, workspace, project):
        guest = User.objects.create(email="guest@plane.so", username="velocity_guest")
        WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
        ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
        outsider = User.objects.create(email="outsider@plane.so", username="velocity_outsider")

        for user in (guest, outsider):
            api_client.force_authenticate(user=user)
            assert api_client.get(url(workspace, project)).status_code == status.HTTP_403_FORBIDDEN
