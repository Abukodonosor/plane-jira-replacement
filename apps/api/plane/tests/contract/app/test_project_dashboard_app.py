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
    IssueActivity,
    IssueAssignee,
    IssueRelation,
    Module,
    ModuleIssue,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)

GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled", "triage")


def make_project(workspace, owner, identifier, member=True):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace, created_by=owner)
    if member:
        ProjectMember.objects.create(project=project, member=owner, role=20, is_active=True)
    return project


def make_states(project):
    return {
        group: State.objects.create(name=group.title(), project=project, workspace=project.workspace, group=group)
        for group in GROUPS
    }


@pytest.fixture
def project(db, workspace, create_user):
    return make_project(workspace, create_user, "DASH")


@pytest.fixture
def states(project):
    return make_states(project)


@pytest.fixture
def teammate(workspace, project):
    user = User.objects.create(email="teammate@plane.so", username="dash_teammate", display_name="teammate")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)
    ProjectMember.objects.create(project=project, member=user, role=15, is_active=True)
    return user


def add_issue(project, state, assignees=(), name="Work item", **extra):
    issue = Issue.objects.create(name=name, project=project, workspace=project.workspace, state=state, **extra)
    for user in assignees:
        IssueAssignee.objects.create(issue=issue, assignee=user, project=project, workspace=project.workspace)
    return issue


def backdate(issue, days):
    Issue.all_objects.filter(pk=issue.pk).update(created_at=timezone.now() - timedelta(days=days))


def state_change(issue, days_ago):
    activity = IssueActivity.objects.create(
        issue=issue, field="state", verb="updated", project=issue.project, workspace=issue.workspace
    )
    IssueActivity.objects.filter(pk=activity.pk).update(created_at=timezone.now() - timedelta(days=days_ago))


def block(issue, blocker):
    """Record "issue is blocked by blocker" the way the relation endpoint stores it."""
    return IssueRelation.objects.create(
        issue=issue,
        related_issue=blocker,
        relation_type="blocked_by",
        project=issue.project,
        workspace=issue.workspace,
    )


def url(workspace, project, endpoint, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    base = f"/api/workspaces/{workspace.slug}/projects/{project.id}/analytics/{endpoint}/"
    return base + (f"?{query}" if query else "")


def refused_for_guest_and_outsider(api_client, workspace, project, endpoint):
    guest = User.objects.create(email="guest@plane.so", username="dash_guest")
    WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
    ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
    outsider = User.objects.create(email="outsider@plane.so", username="dash_outsider")
    WorkspaceMember.objects.create(workspace=workspace, member=outsider, role=15)

    for user in (guest, outsider):
        api_client.force_authenticate(user=user)
        assert api_client.get(url(workspace, project, endpoint)).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.contract
class TestProjectWorkload:
    @pytest.mark.django_db
    def test_splits_open_work_per_assignee_and_unassigned(
        self, session_client, workspace, project, states, create_user, teammate
    ):
        estimate = Estimate.objects.create(name="Points", type="points", project=project)
        three = EstimatePoint.objects.create(estimate=estimate, project=project, key=1, value="3")
        five = EstimatePoint.objects.create(estimate=estimate, project=project, key=2, value="5")
        past = timezone.now().date() - timedelta(days=2)
        future = timezone.now().date() + timedelta(days=2)
        add_issue(project, states["backlog"], [create_user], estimate_point=three, target_date=past)
        add_issue(project, states["started"], [create_user, teammate], estimate_point=five, target_date=future)
        add_issue(project, states["unstarted"], [teammate])
        add_issue(project, states["started"], [], estimate_point=three, target_date=past)
        # finished work is not workload, even when it was late
        add_issue(project, states["completed"], [create_user], target_date=past)
        add_issue(project, states["cancelled"], [teammate], target_date=past)

        response = session_client.get(url(workspace, project, "workload"))

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        rows = {row["assignee_id"]: row for row in data["assignees"]}
        me, mate = rows[str(create_user.id)], rows[str(teammate.id)]
        assert (me["backlog"], me["unstarted"], me["started"], me["total"]) == (1, 0, 1, 2)
        assert (me["estimate_points"], me["overdue"]) == (8, 1)
        assert (mate["backlog"], mate["unstarted"], mate["started"], mate["total"]) == (0, 1, 1, 2)
        assert (mate["estimate_points"], mate["overdue"]) == (5, 0)
        assert mate["display_name"] == "teammate"
        unassigned = data["unassigned"]
        assert unassigned["assignee_id"] is None
        assert (unassigned["started"], unassigned["total"], unassigned["estimate_points"], unassigned["overdue"]) == (
            1,
            1,
            3,
            1,
        )

    @pytest.mark.django_db
    def test_excludes_drafts_triage_archived_deleted_and_removed_assignees(
        self, session_client, workspace, project, states, create_user
    ):
        add_issue(project, states["started"], [create_user])
        add_issue(project, states["started"], [create_user], is_draft=True)
        add_issue(project, states["triage"], [create_user])
        add_issue(project, states["started"], [create_user], archived_at=timezone.now())
        add_issue(project, states["started"], [create_user]).delete()
        unassigned_later = add_issue(project, states["backlog"], [create_user])
        IssueAssignee.objects.get(issue=unassigned_later).delete()

        data = session_client.get(url(workspace, project, "workload")).json()

        assert [(row["assignee_id"], row["total"]) for row in data["assignees"]] == [(str(create_user.id), 1)]
        assert data["unassigned"]["total"] == 1

    @pytest.mark.django_db
    def test_other_projects_do_not_leak(self, session_client, workspace, project, states, create_user):
        other = make_project(workspace, create_user, "OTHER")
        add_issue(other, make_states(other)["started"], [create_user])

        data = session_client.get(url(workspace, project, "workload")).json()

        assert data["assignees"] == []
        assert data["unassigned"]["total"] == 0

    @pytest.mark.django_db
    def test_filters_by_cycle(self, session_client, workspace, project, states, create_user):
        cycle = Cycle.objects.create(name="Sprint", project=project, workspace=workspace, owned_by=create_user)
        in_cycle = add_issue(project, states["started"], [create_user])
        CycleIssue.objects.create(issue=in_cycle, cycle=cycle, project=project, workspace=workspace)
        removed = add_issue(project, states["started"], [create_user])
        CycleIssue.objects.create(issue=removed, cycle=cycle, project=project, workspace=workspace).delete()
        add_issue(project, states["started"], [create_user])

        data = session_client.get(url(workspace, project, "workload", cycle_id=cycle.id)).json()

        assert [row["total"] for row in data["assignees"]] == [1]

    @pytest.mark.django_db
    def test_filters_by_module(self, session_client, workspace, project, states, create_user):
        module = Module.objects.create(name="Epic", project=project, workspace=workspace)
        in_module = add_issue(project, states["backlog"])
        ModuleIssue.objects.create(issue=in_module, module=module, project=project, workspace=workspace)
        add_issue(project, states["backlog"])

        data = session_client.get(url(workspace, project, "workload", module_id=module.id)).json()

        assert data["unassigned"]["total"] == 1

    @pytest.mark.django_db
    def test_rejects_bad_filters(self, session_client, workspace, project, create_user):
        other = make_project(workspace, create_user, "OTHER")
        foreign_cycle = Cycle.objects.create(name="Theirs", project=other, workspace=workspace, owned_by=create_user)
        foreign_module = Module.objects.create(name="Theirs", project=other, workspace=workspace)
        cycle = Cycle.objects.create(name="Ours", project=project, workspace=workspace, owned_by=create_user)
        module = Module.objects.create(name="Ours", project=project, workspace=workspace)

        for params in (
            {"cycle_id": "not-a-uuid"},
            {"module_id": "123"},
            {"cycle_id": foreign_cycle.id},
            {"module_id": foreign_module.id},
            {"cycle_id": cycle.id, "module_id": module.id},
        ):
            response = session_client.get(url(workspace, project, "workload", **params))
            assert response.status_code == status.HTTP_400_BAD_REQUEST, params

    @pytest.mark.django_db
    def test_guest_and_non_member_are_refused(self, api_client, workspace, project):
        refused_for_guest_and_outsider(api_client, workspace, project, "workload")


@pytest.mark.contract
class TestProjectBottlenecks:
    @pytest.mark.django_db
    def test_state_ages_use_last_state_change_or_creation(self, session_client, workspace, project, states):
        moved = add_issue(project, states["started"])
        backdate(moved, 30)
        state_change(moved, 20)
        state_change(moved, 4)  # the latest change is what counts
        never_moved = add_issue(project, states["started"])
        backdate(never_moved, 10)
        add_issue(project, states["backlog"])
        add_issue(project, states["started"], is_draft=True)
        add_issue(project, states["started"], archived_at=timezone.now())

        data = session_client.get(url(workspace, project, "bottlenecks")).json()

        by_group = {row["group"]: row for row in data["states"]}
        # completed, cancelled and triage are not where work waits
        assert set(by_group) == {"backlog", "unstarted", "started"}
        started = by_group["started"]
        assert started["open_work_items"] == 2
        assert started["average_age_days"] == pytest.approx(7, abs=0.1)
        assert started["oldest_age_days"] == pytest.approx(10, abs=0.1)
        assert by_group["backlog"]["open_work_items"] == 1
        assert (by_group["unstarted"]["open_work_items"], by_group["unstarted"]["average_age_days"]) == (0, None)

    @pytest.mark.django_db
    def test_stalled_lists_started_work_past_the_threshold_oldest_first(
        self, session_client, workspace, project, states, create_user
    ):
        stale = add_issue(project, states["started"], [create_user], name="stale")
        backdate(stale, 9)
        staler = add_issue(project, states["started"], name="staler")
        backdate(staler, 20)
        recently_moved = add_issue(project, states["started"], name="recently moved")
        backdate(recently_moved, 30)
        state_change(recently_moved, 2)
        old_backlog = add_issue(project, states["backlog"], name="old backlog")
        backdate(old_backlog, 60)

        data = session_client.get(url(workspace, project, "bottlenecks")).json()["stalled"]

        assert data["threshold_days"] == 7
        assert data["count"] == 2
        assert [item["name"] for item in data["work_items"]] == ["staler", "stale"]
        assert data["work_items"][1]["assignee_ids"] == [str(create_user.id)]
        assert data["work_items"][0]["days_in_state"] == pytest.approx(20, abs=0.1)

        custom = session_client.get(url(workspace, project, "bottlenecks", stalled_days=10, limit=1)).json()
        assert custom["stalled"]["count"] == 1
        assert [item["name"] for item in custom["stalled"]["work_items"]] == ["staler"]

        limited = session_client.get(url(workspace, project, "bottlenecks", limit=1)).json()["stalled"]
        assert (limited["count"], len(limited["work_items"])) == (2, 1)

    @pytest.mark.django_db
    def test_blocked_follows_relation_direction_and_open_blockers(self, session_client, workspace, project, states):
        blocked = add_issue(project, states["started"], name="blocked")
        blocker = add_issue(project, states["backlog"], name="blocker")
        block(blocked, blocker)
        unblocked = add_issue(project, states["started"], name="blocker done")
        block(unblocked, add_issue(project, states["completed"]))
        block(add_issue(project, states["started"], name="blocker cancelled"), add_issue(project, states["cancelled"]))
        removed = add_issue(project, states["started"], name="relation removed")
        block(removed, add_issue(project, states["started"])).delete()
        block(add_issue(project, states["completed"], name="finished anyway"), add_issue(project, states["started"]))
        block(add_issue(project, states["started"], is_draft=True, name="draft"), blocker)

        data = session_client.get(url(workspace, project, "bottlenecks")).json()["blocked"]

        # "blocker" blocks "blocked", not the other way round
        assert data["count"] == 1
        (item,) = data["work_items"]
        assert item["name"] == "blocked"
        assert [b["name"] for b in item["blockers"]] == ["blocker"]
        assert item["blockers"][0]["project_identifier"] == "DASH"
        assert item["hidden_blocker_count"] == 0

    @pytest.mark.django_db
    def test_cross_project_blockers_are_named_only_when_visible(
        self, session_client, workspace, project, states, create_user
    ):
        member_project = make_project(workspace, create_user, "MEMB")
        secret_project = make_project(workspace, create_user, "SECR", member=False)
        member_started = make_states(member_project)["started"]
        blocked = add_issue(project, states["started"], name="blocked")
        block(blocked, add_issue(member_project, member_started, name="visible blocker"))
        block(blocked, add_issue(secret_project, make_states(secret_project)["started"], name="secret blocker"))
        # a work item of another project blocked by ours is that project's problem
        block(add_issue(member_project, member_started, name="theirs"), blocked)

        response = session_client.get(url(workspace, project, "bottlenecks"))

        data = response.json()["blocked"]
        assert data["count"] == 1
        (item,) = data["work_items"]
        assert [(b["name"], b["project_identifier"]) for b in item["blockers"]] == [("visible blocker", "MEMB")]
        assert item["hidden_blocker_count"] == 1
        assert "secret blocker" not in response.content.decode()
        assert "theirs" not in response.content.decode()

    @pytest.mark.django_db
    def test_other_workspaces_do_not_leak(self, session_client, workspace, project, states, create_user):
        other_workspace = Workspace.objects.create(name="Other", owner=create_user, slug="other-workspace")
        WorkspaceMember.objects.create(workspace=other_workspace, member=create_user, role=20)
        foreign = make_project(other_workspace, create_user, "FRGN")
        old = add_issue(foreign, make_states(foreign)["started"], name="foreign")
        backdate(old, 40)

        data = session_client.get(url(workspace, project, "bottlenecks")).json()

        assert all(row["open_work_items"] == 0 for row in data["states"])
        assert data["stalled"]["count"] == 0
        assert data["blocked"]["count"] == 0

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "params",
        [
            {"stalled_days": "abc"},
            {"stalled_days": 0},
            {"stalled_days": 366},
            {"limit": "x"},
            {"limit": 0},
            {"limit": 51},
        ],
    )
    def test_rejects_bad_params(self, session_client, workspace, project, params):
        response = session_client.get(url(workspace, project, "bottlenecks", **params))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_guest_and_non_member_are_refused(self, api_client, workspace, project):
        refused_for_guest_and_outsider(api_client, workspace, project, "bottlenecks")
