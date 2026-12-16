# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for moving a work item to another project of the same workspace.

Pins the rules in docs/prototypes/move-work-items-and-pages.md: permission on both
source and target, one transaction (rollback on failure), a new key in the target with
the old key reserved and redirecting only for people who can see the item now, sub-items
moving along, history kept, and everything that can't carry over listed in the preview.
"""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    FileAsset,
    Intake,
    IntakeIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueLink,
    IssueSequence,
    IssueSubscriber,
    Label,
    Module,
    ModuleIssue,
    MovedEntity,
    Project,
    ProjectMember,
    State,
    UserFavorite,
    Workspace,
    WorkspaceMember,
)
from plane.tests.factories import UserFactory
from plane.utils.move.issue import COMMENT_REFERENCES, ISSUE_REFERENCES, move_issue

ADMIN, MEMBER, GUEST = 20, 15, 5


def _project(workspace, identifier, *members, **extra):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace, **extra)
    for member, role in members:
        ProjectMember.objects.create(workspace=workspace, project=project, member=member, role=role, is_active=True)
    return project


def _states(project, *specs):
    states = {}
    for name, group, default in specs:
        states[name] = State.objects.create(
            name=name, group=group, default=default, project=project, workspace=project.workspace
        )
    return states


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _member(workspace, role=MEMBER):
    user = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    return user


def _url(issue, suffix="move/preview/"):
    return f"/api/workspaces/{issue.workspace.slug}/projects/{issue.project_id}/issues/{issue.id}/{suffix}"


def _body(target, fingerprint=None):
    body = {"target_workspace_slug": target.workspace.slug, "target_project_id": str(target.id)}
    if fingerprint:
        body["fingerprint"] = fingerprint
    return body


def _preview(client, issue, target):
    return client.post(_url(issue), _body(target), format="json")


def _move(client, issue, target):
    preview = _preview(client, issue, target)
    assert preview.status_code == 200, preview.data
    return client.post(_url(issue, "move/"), _body(target, preview.data["fingerprint"]), format="json")


@pytest.fixture
def mover(workspace, create_user):
    return create_user


@pytest.fixture
def source(workspace, mover):
    project = _project(workspace, "SRC", (mover, MEMBER))
    _states(project, ("Todo", "unstarted", True), ("Doing", "started", False), ("Done", "completed", False))
    return project


@pytest.fixture
def target(workspace, mover):
    project = _project(workspace, "DST", (mover, MEMBER))
    _states(project, ("Backlog", "backlog", True), ("Doing", "started", False), ("Shipped", "completed", False))
    # Push the target's numbering past the source's so keys differ visibly.
    for _ in range(3):
        Issue.objects.create(name="existing", project=project, workspace=workspace)
    return project


@pytest.fixture
def issue(source, workspace):
    return Issue.objects.create(
        name="Root",
        project=source,
        workspace=workspace,
        state=State.objects.get(project=source, name="Doing"),
    )


@pytest.mark.contract
class TestIssueMove:
    @pytest.mark.django_db
    def test_preview_lists_mapping_and_drops(self, workspace, mover, source, target, issue):
        child = Issue.objects.create(
            name="Child",
            project=source,
            workspace=workspace,
            parent=issue,
            state=State.objects.get(project=source, name="Todo"),
        )
        other_parent = Issue.objects.create(name="Elsewhere", project=source, workspace=workspace)
        Issue.objects.filter(pk=issue.pk).update(parent=other_parent)

        bug = Label.objects.create(name="Bug", project=source, workspace=workspace)
        Label.objects.create(name="bug", project=target, workspace=workspace)
        only_here = Label.objects.create(name="Only here", project=source, workspace=workspace)
        IssueLabel.objects.create(issue=issue, label=bug, project=source, workspace=workspace)
        IssueLabel.objects.create(issue=child, label=only_here, project=source, workspace=workspace)

        cycle = Cycle.objects.create(name="Sprint 3", project=source, workspace=workspace, owned_by=mover)
        CycleIssue.objects.create(cycle=cycle, issue=issue, project=source, workspace=workspace)
        module = Module.objects.create(name="Billing", project=source, workspace=workspace)
        ModuleIssue.objects.create(module=module, issue=child, project=source, workspace=workspace)

        outsider = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=outsider, role=MEMBER)
        IssueAssignee.objects.create(issue=issue, assignee=outsider, project=source, workspace=workspace)
        IssueAssignee.objects.create(issue=issue, assignee=mover, project=source, workspace=workspace)

        response = _preview(_client(mover), issue, target)

        assert response.status_code == 200, response.data
        items = {item["old_key"]: item for item in response.data["items"]}
        assert items["SRC-1"]["new_key"] == "DST-4"
        assert items["SRC-1"]["state"] == {"from": "Doing", "to": "Doing", "matched_by": "name"}
        assert items["SRC-2"]["new_key"] == "DST-5"
        assert items["SRC-2"]["state"] == {"from": "Todo", "to": "Backlog", "matched_by": "default"}
        assert {(c["from"], c["to"]) for c in response.data["labels"]} == {("Bug", "bug"), ("Only here", None)}
        dropped = {(d["item"], d["type"], d["name"]) for d in response.data["dropped"]}
        assert dropped == {
            ("SRC-1", "cycle", "Sprint 3"),
            ("SRC-2", "module", "Billing"),
            ("SRC-1", "parent", "SRC-3"),
        }
        assert [(p["item"], p["type"]) for p in response.data["removed_people"]] == [("SRC-1", "assignee")]
        assert response.data["fingerprint"]

    @pytest.mark.django_db
    def test_move_rehomes_tree_and_keeps_history(self, workspace, mover, source, target, issue):
        child = Issue.objects.create(name="Child", project=source, workspace=workspace, parent=issue)
        comment = IssueComment.objects.create(
            issue=issue, project=source, workspace=workspace, actor=mover, comment_html="<p>hi</p>"
        )
        link = IssueLink.objects.create(issue=issue, url="https://example.com", project=source, workspace=workspace)
        asset = FileAsset.objects.create(
            asset="ws/a.png",
            workspace=workspace,
            project=source,
            issue=issue,
            entity_type=FileAsset.EntityTypeContext.ISSUE_DESCRIPTION,
        )
        attachment = FileAsset.objects.create(
            asset="ws/b.pdf",
            workspace=workspace,
            project=source,
            issue=child,
            entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        )
        history = IssueActivity.objects.create(
            issue=issue, project=source, workspace=workspace, verb="created", actor=mover
        )
        UserFavorite.objects.create(
            user=mover, entity_type="issue", entity_identifier=issue.id, project=source, workspace=workspace
        )

        response = _move(_client(mover), issue, target)

        assert response.status_code == 200, response.data
        assert response.data["key"] == "DST-4"
        issue.refresh_from_db()
        child.refresh_from_db()
        assert (issue.project_id, issue.sequence_id) == (target.id, 4)
        assert (child.project_id, child.sequence_id, child.parent_id) == (target.id, 5, issue.id)
        assert issue.state.project_id == target.id
        for row in (comment, link, asset, attachment, history):
            row.refresh_from_db()
            assert row.project_id == target.id, row
        comment.description.refresh_from_db()
        assert comment.description.project_id == target.id
        # The old numbers stay reserved in the source, the new ones are issued in the target.
        assert IssueSequence.objects.filter(project=source, sequence=1, issue__isnull=True).exists()
        assert IssueSequence.objects.filter(project=target, sequence=4, issue=issue).exists()
        assert Issue.objects.create(name="next", project=source, workspace=workspace).sequence_id == 3
        assert MovedEntity.objects.filter(entity_id=issue.id, from_project=source, from_sequence_id=1).exists()
        assert IssueActivity.objects.filter(
            issue=issue, field="project", old_value="SRC-1", new_value="DST-4", actor=mover
        ).exists()
        assert not UserFavorite.objects.filter(entity_identifier=issue.id).exists()

    @pytest.mark.django_db
    def test_move_drops_links_and_people_without_access(self, workspace, mover, source, target, issue):
        cycle = Cycle.objects.create(name="Sprint", project=source, workspace=workspace, owned_by=mover)
        CycleIssue.objects.create(cycle=cycle, issue=issue, project=source, workspace=workspace)
        module = Module.objects.create(name="M", project=source, workspace=workspace)
        ModuleIssue.objects.create(module=module, issue=issue, project=source, workspace=workspace)
        label = Label.objects.create(name="Only here", project=source, workspace=workspace)
        IssueLabel.objects.create(issue=issue, label=label, project=source, workspace=workspace)
        workspace_label = Label.objects.create(name="Everywhere", workspace=workspace)
        IssueLabel.objects.create(issue=issue, label=workspace_label, project=source, workspace=workspace)
        estimate = Estimate.objects.create(name="Points", project=source, workspace=workspace)
        point = EstimatePoint.objects.create(estimate=estimate, value="5", key=1, project=source, workspace=workspace)
        Issue.objects.filter(pk=issue.pk).update(estimate_point=point)
        outsider = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=outsider, role=MEMBER)
        IssueAssignee.objects.create(issue=issue, assignee=outsider, project=source, workspace=workspace)
        IssueSubscriber.objects.create(issue=issue, subscriber=outsider, project=source, workspace=workspace)
        IssueAssignee.objects.create(issue=issue, assignee=mover, project=source, workspace=workspace)

        response = _move(_client(mover), issue, target)

        assert response.status_code == 200, response.data
        issue.refresh_from_db()
        assert not CycleIssue.all_objects.filter(issue=issue).exists()
        assert not ModuleIssue.all_objects.filter(issue=issue).exists()
        assert list(IssueLabel.objects.filter(issue=issue).values_list("label_id", flat=True)) == [workspace_label.id]
        assert issue.estimate_point_id is None
        assert list(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == [mover.id]
        assert not IssueSubscriber.objects.filter(issue=issue).exists()

    @pytest.mark.django_db
    def test_stale_preview_is_refused(self, workspace, mover, source, target, issue):
        client = _client(mover)
        fingerprint = _preview(client, issue, target).data["fingerprint"]
        label = Label.objects.create(name="New", project=source, workspace=workspace)
        IssueLabel.objects.create(issue=issue, label=label, project=source, workspace=workspace)

        response = client.post(_url(issue, "move/"), _body(target, fingerprint), format="json")

        assert response.status_code == 409
        issue.refresh_from_db()
        assert issue.project_id == source.id

    @pytest.mark.django_db
    def test_missing_fingerprint_is_refused(self, mover, target, issue):
        response = _client(mover).post(_url(issue, "move/"), _body(target), format="json")
        assert response.status_code == 409

    @pytest.mark.django_db
    def test_failure_rolls_back_everything(self, workspace, mover, source, target, issue):
        child = Issue.objects.create(name="Child", project=source, workspace=workspace, parent=issue)
        comment = IssueComment.objects.create(issue=issue, project=source, workspace=workspace, actor=mover)
        fingerprint = _preview(_client(mover), issue, target).data["fingerprint"]

        # Fail at the very end, after every row has been rewritten.
        with mock.patch.object(IssueActivity.objects, "bulk_create", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                move_issue(mover, workspace.slug, source.id, issue.id, workspace.slug, target.id, fingerprint)

        for row in (issue, child, comment):
            row.refresh_from_db()
            assert row.project_id == source.id
        assert (issue.sequence_id, child.sequence_id) == (1, 2)
        assert IssueSequence.objects.filter(project=source, issue=issue).exists()
        assert not IssueSequence.objects.filter(project=target, issue=issue).exists()
        assert not MovedEntity.objects.exists()


@pytest.mark.contract
class TestIssueMovePermissions:
    @pytest.mark.django_db
    def test_source_guest_is_refused(self, workspace, source, target, issue):
        guest = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=guest, role=GUEST)
        ProjectMember.objects.create(workspace=workspace, project=target, member=guest, role=MEMBER)
        assert _preview(_client(guest), issue, target).status_code == 403

    @pytest.mark.django_db
    def test_workspace_admin_who_is_project_guest_is_refused(self, workspace, source, target, issue):
        admin = _member(workspace, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=source, member=admin, role=GUEST)
        ProjectMember.objects.create(workspace=workspace, project=target, member=admin, role=ADMIN)
        assert _preview(_client(admin), issue, target).status_code == 403

    @pytest.mark.django_db
    def test_non_member_of_source_gets_404(self, workspace, target, issue):
        stranger = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=target, member=stranger, role=MEMBER)
        assert _preview(_client(stranger), issue, target).status_code == 404

    @pytest.mark.django_db
    def test_project_member_removed_from_workspace_gets_404(self, workspace, source, target, issue):
        former = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=former, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=target, member=former, role=ADMIN)
        WorkspaceMember.objects.filter(member=former).update(is_active=False)
        assert _preview(_client(former), issue, target).status_code == 404

    @pytest.mark.django_db
    def test_target_guest_is_refused(self, workspace, source, issue):
        user = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=user, role=MEMBER)
        guest_target = _project(workspace, "GST", (user, GUEST))
        response = _preview(_client(user), issue, guest_target)
        assert response.status_code == 403
        assert response.data["code"] == "target_forbidden"

    @pytest.mark.django_db
    def test_target_without_membership_gets_404(self, workspace, mover, issue):
        closed = _project(workspace, "CLS")
        response = _preview(_client(mover), issue, closed)
        assert response.status_code == 404
        assert response.data["code"] == "target_not_found"

    @pytest.mark.django_db
    def test_archived_target_gets_404(self, workspace, mover, target, issue):
        Project.objects.filter(pk=target.pk).update(archived_at="2026-01-01T00:00:00Z")
        assert _preview(_client(mover), issue, target).status_code == 404

    @pytest.mark.django_db
    def test_target_in_wrong_workspace_slug_gets_404(self, mover, target, issue):
        body = {"target_workspace_slug": "someone-else", "target_project_id": str(target.id)}
        assert _client(mover).post(_url(issue), body, format="json").status_code == 404

    @pytest.mark.django_db
    def test_other_workspace_is_refused_for_work_items(self, mover, issue):
        other = Workspace.objects.create(name="Other", slug="other-ws", owner=mover)
        WorkspaceMember.objects.create(workspace=other, member=mover, role=ADMIN)
        elsewhere = _project(other, "ELS", (mover, ADMIN))
        response = _preview(_client(mover), issue, elsewhere)
        assert response.status_code == 400
        assert response.data["code"] == "work_item_other_workspace"

    @pytest.mark.django_db
    def test_same_project_is_refused(self, mover, source, issue):
        assert _preview(_client(mover), issue, source).data["code"] == "same_project"

    @pytest.mark.django_db
    def test_draft_archived_and_intake_items_are_refused(self, workspace, mover, source, target, issue):
        client = _client(mover)
        Issue.objects.filter(pk=issue.pk).update(archived_at="2026-01-01")
        assert _preview(client, issue, target).data["code"] == "archived"
        Issue.objects.filter(pk=issue.pk).update(archived_at=None, is_draft=True)
        assert _preview(client, issue, target).data["code"] == "draft"
        Issue.objects.filter(pk=issue.pk).update(is_draft=False)
        intake = Intake.objects.create(name="Intake", project=source, workspace=workspace)
        IntakeIssue.objects.create(intake=intake, issue=issue, project=source, workspace=workspace, status=-2)
        assert _preview(client, issue, target).data["code"] == "in_intake"


@pytest.mark.contract
class TestMovedIssueRedirect:
    def _resolve(self, client, workspace, **params):
        return client.get(f"/api/workspaces/{workspace.slug}/moved-items/resolve/", {"kind": "issue", **params})

    @pytest.mark.django_db
    def test_old_key_redirects_for_users_who_can_see_the_target(self, workspace, mover, source, target, issue):
        assert _move(_client(mover), issue, target).status_code == 200
        teammate = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=target, member=teammate, role=MEMBER)

        for client in (_client(mover), _client(teammate)):
            response = self._resolve(client, workspace, identifier="src-1")
            assert response.status_code == 200, response.data
            assert response.data["key"] == "DST-4"
            assert response.data["project_id"] == str(target.id)
        by_id = self._resolve(_client(teammate), workspace, project_id=str(source.id), id=str(issue.id))
        assert by_id.data["key"] == "DST-4"

    @pytest.mark.django_db
    def test_old_key_is_404_without_target_access(self, workspace, mover, source, target, issue):
        left_behind = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=left_behind, role=MEMBER)
        restricted_guest = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=target, member=restricted_guest, role=GUEST)
        assert _move(_client(mover), issue, target).status_code == 200

        for user in (left_behind, restricted_guest):
            assert self._resolve(_client(user), workspace, identifier="SRC-1").status_code == 404

    @pytest.mark.django_db
    def test_unknown_or_unmoved_keys_are_404(self, workspace, mover, source, issue):
        client = _client(mover)
        assert self._resolve(client, workspace, identifier="SRC-1").status_code == 404
        assert self._resolve(client, workspace, identifier="NOPE-1").status_code == 404
        assert self._resolve(client, workspace, identifier="garbage").status_code == 404


@pytest.mark.unit
def test_every_reference_to_issue_and_comment_is_handled():
    """A model that points at Issue or IssueComment must say how a move treats it.

    Fails when someone adds such a model without updating plane/utils/move/issue.py,
    which would otherwise leave rows of a moved item in its old project.
    """

    def references(model):
        return {
            f"{rel.related_model._meta.label}.{rel.field.name}"
            for rel in model._meta.related_objects
            if rel.related_model._meta.app_label == "db"
        }

    assert references(Issue) - set(ISSUE_REFERENCES) == set()
    assert references(IssueComment) - set(COMMENT_REFERENCES) == set()
