# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for moving a page, with its child pages, to a project in another workspace.

Pins: the whole tree (page, project link, labels, comments and their edits, mentions
and events, versions, logs, assets) leaves the old workspace, nothing of it stays
behind; the target needs workspace membership and ADMIN or MEMBER in the project; a
page shared with other projects stays in its workspace; workspace labels map by name;
mentions of things in the old workspace are warned about; the old URL resolves only
for people who can see the page now; a failure rolls everything back; work items
still never leave their workspace.
"""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    FileAsset,
    Issue,
    Label,
    MovedEntity,
    Page,
    PageComment,
    PageCommentEdit,
    PageCommentMention,
    PageCommentThreadEvent,
    PageLabel,
    PageLog,
    PageVersion,
    Project,
    ProjectMember,
    ProjectPage,
    Workspace,
    WorkspaceMember,
)
from plane.tests.factories import UserFactory
from plane.utils.move.page import PAGE_COMMENT_REFERENCES, move_page

ADMIN, MEMBER, GUEST = 20, 15, 5


def _project(workspace, identifier, *members):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace)
    for member, role in members:
        ProjectMember.objects.create(workspace=workspace, project=project, member=member, role=role, is_active=True)
    return project


def _page(project, owner, name, parent=None, access=Page.PUBLIC_ACCESS):
    page = Page.objects.create(workspace=project.workspace, owned_by=owner, access=access, name=name, parent=parent)
    ProjectPage.objects.create(workspace=project.workspace, project=project, page=page)
    return page


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _url(project, page, suffix="move/preview/"):
    return f"/api/workspaces/{project.workspace.slug}/projects/{project.id}/pages/{page.id}/{suffix}"


def _body(target, fingerprint=None):
    body = {"target_workspace_slug": target.workspace.slug, "target_project_id": str(target.id)}
    if fingerprint:
        body["fingerprint"] = fingerprint
    return body


def _preview(client, source, page, target):
    return client.post(_url(source, page), _body(target), format="json")


def _move(client, source, page, target):
    preview = _preview(client, source, page, target)
    assert preview.status_code == 200, preview.data
    return client.post(_url(source, page, "move/"), _body(target, preview.data["fingerprint"]), format="json")


@pytest.fixture
def owner(create_user):
    return create_user


@pytest.fixture
def source(workspace, owner):
    return _project(workspace, "SRC", (owner, MEMBER))


@pytest.fixture
def other_workspace(owner):
    other = Workspace.objects.create(name="Other team", slug="other-team", owner=owner)
    WorkspaceMember.objects.create(workspace=other, member=owner, role=MEMBER)
    return other


@pytest.fixture
def target(other_workspace, owner):
    return _project(other_workspace, "DST", (owner, MEMBER))


@pytest.fixture
def tree(source, owner):
    root = _page(source, owner, "Handbook")
    child = _page(source, owner, "Onboarding", parent=root)
    return root, child


@pytest.mark.contract
class TestPageMoveToOtherWorkspace:
    @pytest.mark.django_db
    def test_whole_tree_leaves_the_old_workspace(self, workspace, other_workspace, owner, source, target, tree):
        root, child = tree
        comment = PageComment.objects.create(page=child, actor=owner, project=source, workspace=workspace)
        PageCommentEdit.objects.create(comment=comment, project=source, workspace=workspace)
        PageCommentMention.objects.create(comment=comment, mentioned_user=owner, project=source, workspace=workspace)
        PageCommentThreadEvent.objects.create(
            thread=comment, event="resolved", actor=owner, project=source, workspace=workspace
        )
        FileAsset.objects.create(
            asset="ws/i.png",
            workspace=workspace,
            project=source,
            page=root,
            entity_type=FileAsset.EntityTypeContext.PAGE_DESCRIPTION,
        )
        PageVersion.objects.create(page=root, workspace=workspace, owned_by=owner)
        PageLog.objects.create(page=root, workspace=workspace, entity_name="image")
        label = Label.objects.create(name="Docs", workspace=workspace)
        PageLabel.objects.create(page=child, label=label, workspace=workspace)
        target_label = Label.objects.create(name="docs", workspace=other_workspace)

        response = _move(_client(owner), source, root, target)

        assert response.status_code == 200, response.data
        assert response.data["workspace_slug"] == "other-team"
        ids = [root.id, child.id]
        assert set(Page.objects.filter(pk__in=ids).values_list("workspace_id", flat=True)) == {other_workspace.id}
        for model, lookup in [
            (ProjectPage, "page_id__in"),
            (PageComment, "page_id__in"),
            (PageCommentEdit, "comment__page_id__in"),
            (PageCommentMention, "comment__page_id__in"),
            (PageCommentThreadEvent, "thread__page_id__in"),
            (FileAsset, "page_id__in"),
            (PageVersion, "page_id__in"),
            (PageLog, "page_id__in"),
            (PageLabel, "page_id__in"),
        ]:
            rows = model.all_objects.filter(**{lookup: ids})
            assert rows.exists(), model
            assert not rows.filter(workspace=workspace).exists(), f"{model.__name__} left in the old workspace"
        assert ProjectPage.objects.get(page=root).project_id == target.id
        assert list(PageLabel.objects.filter(page=child).values_list("label_id", flat=True)) == [target_label.id]
        assert MovedEntity.objects.filter(entity_id=root.id, from_workspace=workspace).exists()

    @pytest.mark.django_db
    def test_preview_names_target_workspace_and_warns_about_old_references(
        self, workspace, owner, source, target, tree
    ):
        root, _ = tree
        work_item = Issue.objects.create(name="Linked", project=source, workspace=workspace)
        PageLog.objects.create(page=root, workspace=workspace, entity_name="issue", entity_identifier=work_item.id)
        label = Label.objects.create(name="Only in old", workspace=workspace)
        PageLabel.objects.create(page=root, label=label, workspace=workspace)

        response = _preview(_client(owner), source, root, target)

        assert response.status_code == 200, response.data
        assert response.data["target"]["workspace_name"] == "Other team"
        assert {"item": "Handbook", "type": "references_stay", "name": "Test Workspace"} in response.data["warnings"]
        assert response.data["labels"] == [{"item": "Handbook", "from": "Only in old", "to": None}]

    @pytest.mark.django_db
    def test_page_shared_with_other_projects_stays(self, workspace, owner, source, target, tree):
        root, child = tree
        sibling_project = _project(workspace, "SIB", (owner, MEMBER))
        ProjectPage.objects.create(workspace=workspace, project=sibling_project, page=child)

        response = _preview(_client(owner), source, root, target)

        assert response.status_code == 400
        assert response.data["code"] == "linked_to_other_projects"

    @pytest.mark.django_db
    def test_failure_rolls_back_everything(self, workspace, owner, source, target, tree):
        root, child = tree
        fingerprint = _preview(_client(owner), source, root, target).data["fingerprint"]

        with mock.patch.object(MovedEntity.objects, "bulk_create", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                move_page(owner, workspace.slug, source.id, root.id, target.workspace.slug, target.id, fingerprint)

        for page in (root, child):
            page.refresh_from_db()
            assert page.workspace_id == workspace.id
            assert ProjectPage.objects.get(page=page).project_id == source.id


@pytest.mark.contract
class TestPageMoveToOtherWorkspacePermissions:
    @pytest.mark.django_db
    def test_target_workspace_non_member_gets_404(self, owner, source, tree):
        stranger_ws = Workspace.objects.create(name="Stranger", slug="stranger", owner=UserFactory())
        closed = _project(stranger_ws, "CLS")
        # Even an (inconsistent) project membership without workspace membership is not enough.
        ProjectMember.objects.create(workspace=stranger_ws, project=closed, member=owner, role=ADMIN)
        assert _preview(_client(owner), source, tree[0], closed).status_code == 404

    @pytest.mark.django_db
    def test_target_project_guest_is_refused(self, other_workspace, owner, source, tree):
        guest_target = _project(other_workspace, "GST", (owner, GUEST))
        response = _preview(_client(owner), source, tree[0], guest_target)
        assert response.status_code == 403

    @pytest.mark.django_db
    def test_target_project_without_membership_gets_404(self, other_workspace, owner, source, tree):
        closed = _project(other_workspace, "CLS")
        assert _preview(_client(owner), source, tree[0], closed).status_code == 404

    @pytest.mark.django_db
    def test_private_page_of_someone_else_is_404(self, workspace, other_workspace, source, target, owner):
        admin = UserFactory()
        WorkspaceMember.objects.create(workspace=workspace, member=admin, role=ADMIN)
        WorkspaceMember.objects.create(workspace=other_workspace, member=admin, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=source, member=admin, role=ADMIN)
        ProjectMember.objects.create(workspace=other_workspace, project=target, member=admin, role=ADMIN)
        secret = _page(source, owner, "Secret", access=Page.PRIVATE_ACCESS)
        assert _preview(_client(admin), source, secret, target).status_code == 404

    @pytest.mark.django_db
    def test_work_items_still_stay_in_their_workspace(self, workspace, owner, source, target):
        issue = Issue.objects.create(name="Task", project=source, workspace=workspace)
        response = _client(owner).post(
            f"/api/workspaces/{workspace.slug}/projects/{source.id}/issues/{issue.id}/move/preview/",
            _body(target),
            format="json",
        )
        assert response.status_code == 400
        assert response.data["code"] == "work_item_other_workspace"


@pytest.mark.contract
class TestMovedPageRedirectAcrossWorkspaces:
    @pytest.mark.django_db
    def test_old_url_resolves_only_for_people_who_can_see_the_page_now(
        self, workspace, other_workspace, owner, source, target, tree
    ):
        root, _ = tree
        teammate = UserFactory()
        WorkspaceMember.objects.create(workspace=other_workspace, member=teammate, role=MEMBER)
        ProjectMember.objects.create(workspace=other_workspace, project=target, member=teammate, role=MEMBER)
        left_behind = UserFactory()
        WorkspaceMember.objects.create(workspace=workspace, member=left_behind, role=MEMBER)
        ProjectMember.objects.create(workspace=workspace, project=source, member=left_behind, role=MEMBER)
        assert _move(_client(owner), source, root, target).status_code == 200

        def resolve(user):
            return _client(user).get(
                f"/api/workspaces/{workspace.slug}/moved-items/resolve/",
                {"kind": "page", "project_id": str(source.id), "id": str(root.id)},
            )

        response = resolve(teammate)
        assert response.status_code == 200
        assert (response.data["workspace_slug"], response.data["project_id"]) == ("other-team", str(target.id))
        assert resolve(left_behind).status_code == 404


@pytest.mark.unit
def test_every_reference_to_page_comment_is_handled():
    references = {
        f"{rel.related_model._meta.label}.{rel.field.name}"
        for rel in PageComment._meta.related_objects
        if rel.related_model._meta.app_label == "db"
    }
    assert references - set(PAGE_COMMENT_REFERENCES) == set()
