# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for page comments (EI-59).

Only people who can see a page may read its comments, and only people who can change it
may write them. These tests walk that matrix (private pages, guests, other projects,
archived and locked pages, archived projects, inactive members) and pin the comment
behaviour: replies, edit history, tombstones on delete, resolve and reopen, and inline
anchors.
"""

from unittest import mock
from uuid import uuid4

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.bgtasks.deletion_task import soft_delete_related_objects
from plane.db.models import (
    Page,
    PageComment,
    PageCommentEdit,
    Project,
    ProjectMember,
    ProjectPage,
    WorkspaceMember,
)
from plane.tests.factories import UserFactory

ADMIN, MEMBER, GUEST = 20, 15, 5


@pytest.fixture(autouse=True)
def _inline_soft_delete():
    # Celery has no broker in tests; run the soft-delete cascade inline.
    with mock.patch(
        "plane.db.mixins.soft_delete_related_objects.delay",
        side_effect=soft_delete_related_objects,
    ):
        yield


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _member(workspace, project, role, is_active=True):
    user = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=role, is_active=is_active)
    return user


def _page(workspace, project, owner, access=Page.PUBLIC_ACCESS, **fields):
    page = Page.objects.create(workspace=workspace, owned_by=owner, access=access, name="pg", **fields)
    ProjectPage.objects.create(workspace=workspace, project=project, page=page)
    return page


def _comment(page, project, actor, parent=None, html="<p>hello</p>", **fields):
    return PageComment.objects.create(
        page=page, project=project, actor=actor, parent=parent, comment_html=html, **fields
    )


def _url(workspace, project, page, comment=None, suffix=""):
    url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/{page.id}/comments/"
    if comment is not None:
        url += f"{comment.id}/"
    return url + suffix


@pytest.fixture
def project(workspace, create_user):
    project = Project.objects.create(name="Docs", identifier="DOCS", workspace=workspace)
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=ADMIN, is_active=True)
    return project


@pytest.fixture
def member(workspace, project):
    return _member(workspace, project, MEMBER)


@pytest.fixture
def page(workspace, project, create_user):
    return _page(workspace, project, create_user)


def _can_read(client, workspace, project, page):
    return client.get(_url(workspace, project, page)).status_code


def _can_write(client, workspace, project, page):
    return client.post(_url(workspace, project, page), {"comment_html": "<p>hi</p>"}, format="json").status_code


@pytest.mark.contract
@pytest.mark.django_db
class TestPageCommentAccess:
    def test_member_reads_and_writes_on_public_page(self, workspace, project, page, member):
        client = _client(member)

        assert _can_read(client, workspace, project, page) == status.HTTP_200_OK
        assert _can_write(client, workspace, project, page) == status.HTTP_201_CREATED

    def test_workspace_member_outside_project_gets_404(self, workspace, project, page):
        outsider = UserFactory()
        WorkspaceMember.objects.create(workspace=workspace, member=outsider, role=MEMBER)
        client = _client(outsider)

        assert _can_read(client, workspace, project, page) == status.HTTP_404_NOT_FOUND
        assert _can_write(client, workspace, project, page) == status.HTTP_404_NOT_FOUND

    def test_inactive_member_gets_404(self, workspace, project, page):
        client = _client(_member(workspace, project, MEMBER, is_active=False))

        assert _can_read(client, workspace, project, page) == status.HTTP_404_NOT_FOUND

    def test_page_of_another_project_gets_404(self, workspace, project, create_user):
        other_project = Project.objects.create(name="Other", identifier="OTHR", workspace=workspace)
        other_member = _member(workspace, other_project, MEMBER)
        ProjectMember.objects.create(
            workspace=workspace, project=project, member=other_member, role=MEMBER, is_active=True
        )
        foreign_page = _page(workspace, other_project, create_user)
        client = _client(other_member)

        # the member can see the page through its own project, but not through this one
        assert _can_read(client, workspace, project, foreign_page) == status.HTTP_404_NOT_FOUND
        assert _can_write(client, workspace, project, foreign_page) == status.HTTP_404_NOT_FOUND
        assert _can_read(client, workspace, other_project, foreign_page) == status.HTTP_200_OK

    def test_private_page_hidden_from_other_members(self, workspace, project, create_user, member):
        private = _page(workspace, project, create_user, access=Page.PRIVATE_ACCESS)
        _comment(private, project, create_user)
        client = _client(member)

        assert _can_read(client, workspace, project, private) == status.HTTP_404_NOT_FOUND
        assert _can_write(client, workspace, project, private) == status.HTTP_404_NOT_FOUND

    def test_owner_comments_on_own_private_page(self, session_client, workspace, project, create_user):
        private = _page(workspace, project, create_user, access=Page.PRIVATE_ACCESS)

        assert _can_write(session_client, workspace, project, private) == status.HTTP_201_CREATED

    def test_guest_cannot_see_others_page_without_view_all(self, workspace, project, page):
        client = _client(_member(workspace, project, GUEST))

        assert _can_read(client, workspace, project, page) == status.HTTP_404_NOT_FOUND
        assert _can_write(client, workspace, project, page) == status.HTTP_404_NOT_FOUND

    def test_guest_with_view_all_reads_but_cannot_write(self, workspace, project, page):
        project.guest_view_all_features = True
        project.save()
        client = _client(_member(workspace, project, GUEST))

        assert _can_read(client, workspace, project, page) == status.HTTP_200_OK
        assert _can_write(client, workspace, project, page) == status.HTTP_403_FORBIDDEN

    @pytest.mark.parametrize("fields", [{"archived_at": "2026-01-01"}, {"is_locked": True}])
    def test_archived_or_locked_page_is_read_only(self, workspace, project, create_user, member, fields):
        frozen = _page(workspace, project, create_user, **fields)
        thread = _comment(frozen, project, member)
        client = _client(member)

        assert _can_read(client, workspace, project, frozen) == status.HTTP_200_OK
        assert _can_write(client, workspace, project, frozen) == status.HTTP_403_FORBIDDEN
        patch = client.patch(_url(workspace, project, frozen, thread), {"comment_html": "<p>x</p>"}, format="json")
        assert patch.status_code == status.HTTP_403_FORBIDDEN
        assert client.delete(_url(workspace, project, frozen, thread)).status_code == status.HTTP_403_FORBIDDEN
        resolve = client.post(_url(workspace, project, frozen, thread, "resolve/"))
        assert resolve.status_code == status.HTTP_403_FORBIDDEN

    def test_archived_project_gets_404(self, session_client, workspace, project, page):
        project.archived_at = "2026-01-01T00:00:00Z"
        project.save()

        assert _can_read(session_client, workspace, project, page) == status.HTTP_404_NOT_FOUND

    def test_comment_of_another_page_is_not_reachable(self, session_client, workspace, project, page, create_user):
        other_page = _page(workspace, project, create_user)
        foreign = _comment(other_page, project, create_user)

        for response in (
            session_client.patch(_url(workspace, project, page, foreign), {"comment_html": "<p>x</p>"}, format="json"),
            session_client.delete(_url(workspace, project, page, foreign)),
            session_client.post(_url(workspace, project, page, foreign, "resolve/")),
            session_client.get(_url(workspace, project, page, foreign, "history/")),
        ):
            assert response.status_code == status.HTTP_404_NOT_FOUND
        foreign.refresh_from_db()
        assert foreign.comment_html == "<p>hello</p>"

    def test_history_hidden_from_users_who_cannot_see_the_page(self, workspace, project, create_user, member):
        private = _page(workspace, project, create_user, access=Page.PRIVATE_ACCESS)
        thread = _comment(private, project, create_user)

        response = _client(member).get(_url(workspace, project, private, thread, "history/"))

        assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.contract
@pytest.mark.django_db
class TestPageCommentThreads:
    def test_reply_to_a_reply_joins_the_thread(self, session_client, workspace, project, page, create_user):
        root = _comment(page, project, create_user)
        reply = _comment(page, project, create_user, parent=root)

        response = session_client.post(
            _url(workspace, project, page), {"comment_html": "<p>r2</p>", "parent": str(reply.id)}, format="json"
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["parent"] == str(root.id)

    def test_reply_to_comment_of_another_page_is_rejected(self, session_client, workspace, project, page, create_user):
        foreign = _comment(_page(workspace, project, create_user), project, create_user)

        response = session_client.post(
            _url(workspace, project, page), {"comment_html": "<p>r</p>", "parent": str(foreign.id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("html", ["", "<p>   </p>", "<p></p>"])
    def test_empty_comment_is_rejected(self, session_client, workspace, project, page, html):
        response = session_client.post(_url(workspace, project, page), {"comment_html": html}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_comment_html_is_sanitised(self, session_client, workspace, project, page):
        response = session_client.post(
            _url(workspace, project, page), {"comment_html": "<p>ok<script>alert(1)</script></p>"}, format="json"
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert "<script" not in response.json()["comment_html"]

    def test_list_returns_threads_and_replies(self, session_client, workspace, project, page, create_user, member):
        root = _comment(page, project, create_user)
        _comment(page, project, member, parent=root)

        response = session_client.get(_url(workspace, project, page))

        assert response.status_code == status.HTTP_200_OK
        assert [c["parent"] for c in response.json()] == [None, str(root.id)]


@pytest.mark.contract
@pytest.mark.django_db
class TestPageCommentEditAndDelete:
    def test_author_edit_keeps_history_and_marks_edited(self, session_client, workspace, project, page, create_user):
        comment = _comment(page, project, create_user, html="<p>first</p>")

        response = session_client.patch(
            _url(workspace, project, page, comment), {"comment_html": "<p>second</p>"}, format="json"
        )
        history = session_client.get(_url(workspace, project, page, comment, "history/"))

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["edited_at"] is not None
        assert response.json()["edit_count"] == 1
        assert [edit["comment_html"] for edit in history.json()] == ["<p>first</p>"]

    def test_unchanged_edit_adds_no_history(self, session_client, workspace, project, page, create_user):
        comment = _comment(page, project, create_user, html="<p>same</p>")

        response = session_client.patch(
            _url(workspace, project, page, comment), {"comment_html": "<p>same</p>"}, format="json"
        )

        assert response.json()["edited_at"] is None
        assert not PageCommentEdit.objects.filter(comment=comment).exists()

    def test_cannot_edit_or_delete_someone_elses_comment(self, workspace, project, page, create_user, member):
        # even a project admin cannot rewrite or remove another person's words
        theirs = _comment(page, project, member)
        admin = _client(create_user)

        patch = admin.patch(_url(workspace, project, page, theirs), {"comment_html": "<p>x</p>"}, format="json")
        delete = admin.delete(_url(workspace, project, page, theirs))

        assert patch.status_code == status.HTTP_403_FORBIDDEN
        assert delete.status_code == status.HTTP_403_FORBIDDEN
        assert PageComment.objects.filter(pk=theirs.pk).exists()

    def test_deleting_a_reply_removes_it_and_its_history(self, session_client, workspace, project, page, create_user):
        root = _comment(page, project, create_user)
        reply = _comment(page, project, create_user, parent=root)
        session_client.patch(_url(workspace, project, page, reply), {"comment_html": "<p>v2</p>"}, format="json")

        response = session_client.delete(_url(workspace, project, page, reply))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not PageComment.objects.filter(pk=reply.pk).exists()
        assert not PageCommentEdit.all_objects.filter(comment_id=reply.pk).exists()
        assert PageComment.objects.filter(pk=root.pk).exists()

    def test_deleting_thread_starter_keeps_others_replies(
        self, session_client, workspace, project, page, create_user, member
    ):
        root = _comment(page, project, create_user, html="<p>secret</p>")
        reply = _comment(page, project, member, parent=root)

        response = session_client.delete(_url(workspace, project, page, root))
        listed = session_client.get(_url(workspace, project, page)).json()

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert PageComment.objects.filter(pk=reply.pk).exists()
        listed_root = next(c for c in listed if c["id"] == str(root.id))
        assert listed_root["is_removed"] is True
        assert listed_root["comment_html"] == "" and listed_root["actor"] is None

    def test_tombstone_goes_once_its_last_reply_is_deleted(self, workspace, project, page, create_user, member):
        root = _comment(page, project, create_user)
        reply = _comment(page, project, member, parent=root)
        _client(create_user).delete(_url(workspace, project, page, root))

        _client(member).delete(_url(workspace, project, page, reply))

        assert not PageComment.objects.filter(pk=root.pk).exists()

    def test_deleting_a_lone_thread_deletes_it(self, session_client, workspace, project, page, create_user):
        root = _comment(page, project, create_user)

        session_client.delete(_url(workspace, project, page, root))

        assert not PageComment.objects.filter(pk=root.pk).exists()


@pytest.mark.contract
@pytest.mark.django_db
class TestPageCommentResolve:
    def test_any_writer_can_resolve_and_reopen_a_thread(self, workspace, project, page, create_user, member):
        thread = _comment(page, project, create_user)
        client = _client(member)

        resolved = client.post(_url(workspace, project, page, thread, "resolve/"))
        reopened = client.delete(_url(workspace, project, page, thread, "resolve/"))

        assert resolved.status_code == status.HTTP_200_OK
        assert resolved.json()["resolved_at"] is not None
        assert resolved.json()["resolved_by"] == str(member.id)
        assert reopened.status_code == status.HTTP_200_OK
        assert reopened.json()["resolved_at"] is None

    def test_a_reply_cannot_be_resolved(self, session_client, workspace, project, page, create_user):
        reply = _comment(page, project, create_user, parent=_comment(page, project, create_user))

        response = session_client.post(_url(workspace, project, page, reply, "resolve/"))

        assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.contract
@pytest.mark.django_db
class TestInlineCommentAnchors:
    def test_thread_can_be_anchored_to_text(self, session_client, workspace, project, page):
        anchor_id = str(uuid4())

        response = session_client.post(
            _url(workspace, project, page),
            {"comment_html": "<p>why?</p>", "anchor_id": anchor_id, "anchor_text": "Heading text"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["anchor_id"] == anchor_id
        assert response.json()["anchor_text"] == "Heading text"

    def test_one_thread_per_anchor(self, session_client, workspace, project, page, create_user):
        anchor_id = uuid4()
        _comment(page, project, create_user, anchor_id=anchor_id)

        response = session_client.post(
            _url(workspace, project, page), {"comment_html": "<p>b</p>", "anchor_id": str(anchor_id)}, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_reply_cannot_carry_an_anchor(self, session_client, workspace, project, page, create_user):
        root = _comment(page, project, create_user)

        response = session_client.post(
            _url(workspace, project, page),
            {"comment_html": "<p>r</p>", "parent": str(root.id), "anchor_id": str(uuid4())},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_anchor_text_is_capped(self, session_client, workspace, project, page):
        response = session_client.post(
            _url(workspace, project, page),
            {"comment_html": "<p>a</p>", "anchor_id": str(uuid4()), "anchor_text": "x" * 5000},
            format="json",
        )

        assert len(response.json()["anchor_text"]) == 1000

    def test_anchor_text_dropped_without_an_anchor(self, session_client, workspace, project, page):
        response = session_client.post(
            _url(workspace, project, page), {"comment_html": "<p>a</p>", "anchor_text": "stray"}, format="json"
        )

        assert response.json()["anchor_text"] == ""
