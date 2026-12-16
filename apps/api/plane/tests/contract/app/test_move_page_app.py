# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for moving a project page, with its child pages, to another project.

Pins: only the owner or a project admin moves a page; a private page is its owner's
alone (404 for everyone else); guests never move pages; the target needs ADMIN or
MEMBER; child pages, comments and assets follow; other people's private child pages
stay behind without being named; the old URL resolves only for people who can see the
page now; a failure rolls everything back.
"""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    FileAsset,
    Label,
    MovedEntity,
    Page,
    PageComment,
    PageLabel,
    Project,
    ProjectMember,
    ProjectPage,
    UserFavorite,
    Workspace,
    WorkspaceMember,
)
from plane.tests.factories import UserFactory
from plane.utils.move.page import PAGE_REFERENCES, move_page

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


def _member(workspace, role=MEMBER):
    user = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    return user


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


def _move(client, source, page, target):
    preview = client.post(_url(source, page), _body(target), format="json")
    assert preview.status_code == 200, preview.data
    return client.post(_url(source, page, "move/"), _body(target, preview.data["fingerprint"]), format="json")


def _project_of(page):
    return ProjectPage.objects.get(page=page).project_id


@pytest.fixture
def owner(create_user):
    return create_user


@pytest.fixture
def source(workspace, owner):
    return _project(workspace, "SRC", (owner, MEMBER))


@pytest.fixture
def target(workspace, owner):
    return _project(workspace, "DST", (owner, MEMBER))


@pytest.fixture
def tree(source, owner):
    root = _page(source, owner, "root")
    child = _page(source, owner, "child", parent=root)
    grandchild = _page(source, owner, "grandchild", parent=child)
    return root, child, grandchild


@pytest.mark.contract
class TestPageMove:
    @pytest.mark.django_db
    def test_owner_moves_page_with_children_comments_and_assets(self, workspace, owner, source, target, tree):
        root, child, grandchild = tree
        comment = PageComment.objects.create(
            page=child, actor=owner, project=source, workspace=workspace, comment_html="<p>x</p>"
        )
        image = FileAsset.objects.create(
            asset="ws/i.png",
            workspace=workspace,
            project=source,
            page=grandchild,
            entity_type=FileAsset.EntityTypeContext.PAGE_DESCRIPTION,
        )
        UserFavorite.objects.create(
            user=owner, entity_type="page", entity_identifier=root.id, project=source, workspace=workspace
        )

        response = _move(_client(owner), source, root, target)

        assert response.status_code == 200, response.data
        for page in tree:
            assert _project_of(page) == target.id
        child.refresh_from_db()
        assert child.parent_id == root.id
        comment.refresh_from_db()
        image.refresh_from_db()
        assert (comment.project_id, image.project_id) == (target.id, target.id)
        assert MovedEntity.objects.filter(entity_type="page", from_project=source).count() == 3
        assert not UserFavorite.objects.filter(entity_identifier=root.id).exists()

    @pytest.mark.django_db
    def test_labels_map_by_name_and_parent_outside_tree_is_dropped(self, workspace, owner, source, target):
        parent = _page(source, owner, "Handbook")
        page = _page(source, owner, "Chapter", parent=parent)
        same = Label.objects.create(name="Docs", project=source, workspace=workspace)
        mapped = Label.objects.create(name="docs", project=target, workspace=workspace)
        missing = Label.objects.create(name="Draft", project=source, workspace=workspace)
        PageLabel.objects.create(page=page, label=same, workspace=workspace)
        PageLabel.objects.create(page=page, label=missing, workspace=workspace)
        client = _client(owner)

        preview = client.post(_url(source, page), _body(target), format="json")
        assert {(c["from"], c["to"]) for c in preview.data["labels"]} == {("Docs", "docs"), ("Draft", None)}
        assert [(d["type"], d["name"]) for d in preview.data["dropped"]] == [("parent", "Handbook")]

        assert _move(client, source, page, target).status_code == 200
        page.refresh_from_db()
        assert page.parent_id is None
        assert list(PageLabel.objects.filter(page=page).values_list("label_id", flat=True)) == [mapped.id]
        assert _project_of(parent) == source.id

    @pytest.mark.django_db
    def test_other_peoples_private_children_stay_behind_unnamed(self, workspace, owner, source, target, tree):
        root, child, _ = tree
        colleague = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=colleague, role=MEMBER)
        secret = _page(source, colleague, "Secret plans", parent=root, access=Page.PRIVATE_ACCESS)
        under_secret = _page(source, colleague, "Under secret", parent=secret)
        client = _client(owner)

        preview = client.post(_url(source, root), _body(target), format="json")
        assert "Secret plans" not in str(preview.data)
        assert {"item": "root", "type": "hidden_children_stay", "name": ""} in preview.data["warnings"]

        assert _move(client, source, root, target).status_code == 200
        secret.refresh_from_db()
        assert (_project_of(secret), secret.parent_id) == (source.id, None)
        assert _project_of(under_secret) == source.id
        assert _project_of(child) == target.id

    @pytest.mark.django_db
    def test_failure_rolls_back_everything(self, workspace, owner, source, target, tree):
        root, child, _ = tree
        fingerprint = _client(owner).post(_url(source, root), _body(target), format="json").data["fingerprint"]

        with mock.patch.object(MovedEntity.objects, "bulk_create", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                move_page(owner, workspace.slug, source.id, root.id, workspace.slug, target.id, fingerprint)

        for page in tree:
            assert _project_of(page) == source.id

    @pytest.mark.django_db
    def test_stale_preview_is_refused(self, workspace, owner, source, target, tree):
        root = tree[0]
        client = _client(owner)
        fingerprint = client.post(_url(source, root), _body(target), format="json").data["fingerprint"]
        _page(source, owner, "late child", parent=root)

        response = client.post(_url(source, root, "move/"), _body(target, fingerprint), format="json")
        assert response.status_code == 409
        assert _project_of(root) == source.id


@pytest.mark.contract
class TestPageMovePermissions:
    @pytest.mark.django_db
    def test_project_admin_moves_someone_elses_public_page(self, workspace, owner, source, target):
        admin = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=admin, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=target, member=admin, role=MEMBER)
        page = _page(source, owner, "public")
        assert _move(_client(admin), source, page, target).status_code == 200

    @pytest.mark.django_db
    def test_member_who_is_not_owner_is_refused(self, workspace, owner, source, target):
        member = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=member, role=MEMBER)
        ProjectMember.objects.create(workspace=workspace, project=target, member=member, role=MEMBER)
        page = _page(source, owner, "public")
        assert _client(member).post(_url(source, page), _body(target), format="json").status_code == 403

    @pytest.mark.django_db
    def test_private_page_is_404_even_for_project_admin(self, workspace, owner, source, target):
        admin = _member(workspace, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=source, member=admin, role=ADMIN)
        ProjectMember.objects.create(workspace=workspace, project=target, member=admin, role=ADMIN)
        page = _page(source, owner, "mine", access=Page.PRIVATE_ACCESS)
        assert _client(admin).post(_url(source, page), _body(target), format="json").status_code == 404
        # The owner can.
        assert _move(_client(owner), source, page, target).status_code == 200

    @pytest.mark.django_db
    def test_guests_are_refused(self, workspace, source, target):
        guest = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=guest, role=GUEST)
        ProjectMember.objects.create(workspace=workspace, project=target, member=guest, role=MEMBER)
        own_page = _page(source, guest, "guest page")
        assert _client(guest).post(_url(source, own_page), _body(target), format="json").status_code == 403

    @pytest.mark.django_db
    def test_restricted_guest_cannot_see_other_pages(self, workspace, owner, source, target):
        guest = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=guest, role=GUEST)
        page = _page(source, owner, "not yours")
        assert _client(guest).post(_url(source, page), _body(target), format="json").status_code == 404

    @pytest.mark.django_db
    def test_target_guest_and_non_member_are_refused(self, workspace, owner, source, tree):
        root = tree[0]
        guest_target = _project(workspace, "GST", (owner, GUEST))
        closed_target = _project(workspace, "CLS")
        client = _client(owner)
        assert client.post(_url(source, root), _body(guest_target), format="json").status_code == 403
        assert client.post(_url(source, root), _body(closed_target), format="json").status_code == 404

    @pytest.mark.django_db
    def test_non_member_of_source_gets_404(self, workspace, owner, source, target):
        stranger = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=target, member=stranger, role=MEMBER)
        page = _page(source, owner, "public")
        assert _client(stranger).post(_url(source, page), _body(target), format="json").status_code == 404

    @pytest.mark.django_db
    def test_other_workspace_is_not_supported_yet(self, owner, source, tree):
        other = Workspace.objects.create(name="Other", slug="other-ws", owner=owner)
        WorkspaceMember.objects.create(workspace=other, member=owner, role=ADMIN)
        elsewhere = _project(other, "ELS", (owner, ADMIN))
        response = _client(owner).post(_url(source, tree[0]), _body(elsewhere), format="json")
        assert response.status_code == 400
        assert response.data["code"] == "page_other_workspace_unsupported"

    @pytest.mark.django_db
    def test_archived_page_is_refused(self, owner, source, target, tree):
        root = tree[0]
        Page.objects.filter(pk=root.pk).update(archived_at="2026-01-01")
        response = _client(owner).post(_url(source, root), _body(target), format="json")
        assert response.data["code"] == "archived"


@pytest.mark.contract
class TestMovedPageRedirect:
    def _resolve(self, user, workspace, source, page):
        return _client(user).get(
            f"/api/workspaces/{workspace.slug}/moved-items/resolve/",
            {"kind": "page", "project_id": str(source.id), "id": str(page.id)},
        )

    @pytest.mark.django_db
    def test_resolves_only_for_people_who_can_see_the_page_now(self, workspace, owner, source, target):
        page = _page(source, owner, "public")
        secret = _page(source, owner, "private", access=Page.PRIVATE_ACCESS)
        teammate = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=target, member=teammate, role=MEMBER)
        left_behind = _member(workspace)
        ProjectMember.objects.create(workspace=workspace, project=source, member=left_behind, role=MEMBER)
        assert _move(_client(owner), source, page, target).status_code == 200
        assert _move(_client(owner), source, secret, target).status_code == 200

        response = self._resolve(teammate, workspace, source, page)
        assert response.status_code == 200
        assert response.data["project_id"] == str(target.id)
        assert self._resolve(left_behind, workspace, source, page).status_code == 404
        assert self._resolve(teammate, workspace, source, secret).status_code == 404
        assert self._resolve(owner, workspace, source, secret).status_code == 200


@pytest.mark.contract
class TestMoveTargets:
    @pytest.mark.django_db
    def test_lists_projects_where_user_can_create(self, workspace, owner, source, target):
        _project(workspace, "GST", (owner, GUEST))
        _project(workspace, "CLS")
        response = _client(owner).get(f"/api/workspaces/{workspace.slug}/move-targets/")
        assert response.status_code == 200
        assert sorted(p["identifier"] for p in response.data) == ["DST", "SRC"]

    @pytest.mark.django_db
    def test_other_workspace_is_404_for_non_members(self, owner):
        other = Workspace.objects.create(name="Other", slug="other-ws", owner=UserFactory())
        assert _client(owner).get(f"/api/workspaces/{other.slug}/move-targets/").status_code == 404


@pytest.mark.unit
def test_every_reference_to_page_is_handled():
    references = {
        f"{rel.related_model._meta.label}.{rel.field.name}"
        for rel in Page._meta.related_objects
        if rel.related_model._meta.app_label == "db"
    }
    assert references - set(PAGE_REFERENCES) == set()
