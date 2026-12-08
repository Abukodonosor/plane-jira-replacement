# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for the manual page order (drag and drop in the page tree).

The order lives in Page.sort_order and is shared by everyone, so a reorder is checked like
any other change to the page: same project, no cycles, locked and archived pages stay put,
and other people's private pages are neither revealed nor moved out of place.
"""

from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Page, Project, ProjectMember, ProjectPage, WorkspaceMember
from plane.tests.factories import UserFactory

ADMIN, MEMBER, GUEST = 20, 15, 5


@pytest.fixture(autouse=True)
def _no_background_tasks():
    with mock.patch("plane.app.views.page.base.page_transaction"):
        yield


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _member(workspace, project, role):
    user = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=role, is_active=True)
    return user


_clock = {"now": timezone.now() - timedelta(days=1)}


def _page(workspace, project, owner, name, parent=None, access=Page.PUBLIC_ACCESS, **fields):
    page = Page.objects.create(workspace=workspace, owned_by=owner, access=access, name=name, parent=parent, **fields)
    # distinct, increasing creation times so the tie-break order is the creation order
    _clock["now"] += timedelta(seconds=1)
    Page.objects.filter(pk=page.pk).update(created_at=_clock["now"])
    ProjectPage.objects.create(workspace=workspace, project=project, page=page)
    page.refresh_from_db()
    return page


def _reorder(client, workspace, project, page, **body):
    url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/{page.id}/reorder/"
    return client.post(url, body, format="json")


def _order(client, workspace, project, parent=None):
    """Names of the visible children of parent, in the order the client shows them."""
    pages = client.get(f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/").json()
    children = [p for p in pages if p["parent"] == (str(parent.id) if parent else None) and not p["archived_at"]]
    children.sort(key=lambda p: (p["sort_order"], p["created_at"], p["id"]))
    return [p["name"] for p in children]


@pytest.fixture
def project(workspace, create_user):
    project = Project.objects.create(name="Docs", identifier="DOCS", workspace=workspace)
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=ADMIN, is_active=True)
    return project


@pytest.fixture
def pages(workspace, project, create_user):
    return {name: _page(workspace, project, create_user, name) for name in ("a", "b", "c")}


@pytest.mark.contract
@pytest.mark.django_db
class TestManualOrder:
    def test_default_order_is_creation_order(self, session_client, workspace, project, pages):
        assert _order(session_client, workspace, project) == ["a", "b", "c"]

    def test_move_to_first(self, session_client, workspace, project, pages):
        response = _reorder(session_client, workspace, project, pages["c"], after=None)

        assert response.status_code == status.HTTP_200_OK
        # a free spot needs no renumbering
        assert response.json()["renumbered"] is False
        assert _order(session_client, workspace, project) == ["c", "a", "b"]

    def test_move_after_a_sibling(self, session_client, workspace, project, pages):
        _reorder(session_client, workspace, project, pages["a"], after=str(pages["c"].id))

        assert _order(session_client, workspace, project) == ["b", "c", "a"]

    def test_order_is_shared_with_other_members(self, session_client, workspace, project, pages):
        _reorder(session_client, workspace, project, pages["c"], after=None)
        other = _client(_member(workspace, project, MEMBER))

        assert _order(other, workspace, project) == ["c", "a", "b"]

    def test_nest_under_another_page(self, session_client, workspace, project, pages):
        response = _reorder(session_client, workspace, project, pages["b"], parent=str(pages["a"].id), after=None)

        assert response.status_code == status.HTTP_200_OK
        assert _order(session_client, workspace, project) == ["a", "c"]
        assert _order(session_client, workspace, project, parent=pages["a"]) == ["b"]

    def test_move_back_to_top_level(self, session_client, workspace, project, pages, create_user):
        child = _page(workspace, project, create_user, "child", parent=pages["a"])

        _reorder(session_client, workspace, project, child, parent=None, after=str(pages["a"].id))

        assert _order(session_client, workspace, project) == ["a", "child", "b", "c"]

    def test_many_moves_between_the_same_neighbours(self, session_client, workspace, project, pages):
        # each move halves the gap after "a" until it is too small and the group is renumbered
        for step in range(70):
            moving = pages["b"] if step % 2 else pages["c"]
            response = _reorder(session_client, workspace, project, moving, after=str(pages["a"].id))
            assert response.status_code == status.HTTP_200_OK
            expected = ["a", moving.name] + [n for n in ("b", "c") if n != moving.name]
            assert _order(session_client, workspace, project) == expected

    def test_new_page_goes_first(self, session_client, workspace, project, pages):
        _reorder(session_client, workspace, project, pages["c"], after=None)

        response = session_client.post(f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/", {"name": "d"})

        assert response.status_code == status.HTTP_201_CREATED
        assert _order(session_client, workspace, project) == ["d", "c", "a", "b"]

    def test_reorder_does_not_count_as_an_edit(self, session_client, workspace, project, pages):
        before = pages["c"].updated_at

        _reorder(session_client, workspace, project, pages["c"], after=None)

        pages["c"].refresh_from_db()
        assert pages["c"].updated_at == before

    def test_sort_order_cannot_be_set_through_update(self, session_client, workspace, project, pages):
        url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/{pages['c'].id}/"

        session_client.patch(url, {"sort_order": -1}, format="json")

        pages["c"].refresh_from_db()
        assert pages["c"].sort_order == Page.DEFAULT_SORT_ORDER


@pytest.mark.contract
@pytest.mark.django_db
class TestReorderRules:
    def test_cannot_nest_under_own_descendant(self, session_client, workspace, project, pages, create_user):
        child = _page(workspace, project, create_user, "child", parent=pages["a"])

        response = _reorder(session_client, workspace, project, pages["a"], parent=str(child.id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        pages["a"].refresh_from_db()
        assert pages["a"].parent_id is None

    def test_cannot_nest_under_itself(self, session_client, workspace, project, pages):
        response = _reorder(session_client, workspace, project, pages["a"], parent=str(pages["a"].id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_parent_from_another_project_is_rejected(self, session_client, workspace, project, pages, create_user):
        other = Project.objects.create(name="Other", identifier="OTHR", workspace=workspace)
        foreign = _page(workspace, other, create_user, "foreign")

        response = _reorder(session_client, workspace, project, pages["a"], parent=str(foreign.id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_neighbour_from_another_project_is_rejected(self, session_client, workspace, project, pages, create_user):
        other = Project.objects.create(name="Other", identifier="OTHR", workspace=workspace)
        foreign = _page(workspace, other, create_user, "foreign")

        response = _reorder(session_client, workspace, project, pages["a"], after=str(foreign.id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_neighbour_must_be_a_sibling(self, session_client, workspace, project, pages, create_user):
        nested = _page(workspace, project, create_user, "nested", parent=pages["b"])

        response = _reorder(session_client, workspace, project, pages["a"], parent=None, after=str(nested.id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("fields", [{"is_locked": True}, {"archived_at": "2026-01-01"}])
    def test_locked_or_archived_page_stays_put(self, session_client, workspace, project, pages, fields):
        Page.objects.filter(pk=pages["c"].pk).update(**fields)

        response = _reorder(session_client, workspace, project, pages["c"], after=None)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        pages["c"].refresh_from_db()
        assert pages["c"].sort_order == Page.DEFAULT_SORT_ORDER

    def test_cannot_nest_under_archived_page(self, session_client, workspace, project, pages):
        Page.objects.filter(pk=pages["a"].pk).update(archived_at="2026-01-01")

        response = _reorder(session_client, workspace, project, pages["b"], parent=str(pages["a"].id))

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_guest_cannot_reorder(self, workspace, project, pages):
        project.guest_view_all_features = True
        project.save()
        guest = _client(_member(workspace, project, GUEST))

        response = _reorder(guest, workspace, project, pages["c"], after=None)

        assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.contract
@pytest.mark.django_db
class TestPrivatePagesInTheOrder:
    def test_cannot_reorder_another_users_private_page(self, session_client, workspace, project, pages):
        owner = _member(workspace, project, MEMBER)
        hidden = _page(workspace, project, owner, "hidden", access=Page.PRIVATE_ACCESS)

        response = _reorder(session_client, workspace, project, hidden, after=None)

        assert response.status_code == status.HTTP_403_FORBIDDEN
        hidden.refresh_from_db()
        assert hidden.sort_order == Page.DEFAULT_SORT_ORDER

    @pytest.mark.parametrize("role", ["parent", "after"])
    def test_hidden_page_gets_the_same_answer_as_a_missing_one(self, session_client, workspace, project, pages, role):
        owner = _member(workspace, project, MEMBER)
        hidden = _page(workspace, project, owner, "hidden", access=Page.PRIVATE_ACCESS)
        missing = "00000000-0000-0000-0000-000000000000"

        hidden_response = _reorder(session_client, workspace, project, pages["a"], **{role: str(hidden.id)})
        missing_response = _reorder(session_client, workspace, project, pages["a"], **{role: missing})

        assert hidden_response.status_code == missing_response.status_code == status.HTTP_400_BAD_REQUEST
        assert hidden_response.json() == missing_response.json()

    def test_hidden_sibling_keeps_its_place(self, session_client, workspace, project, create_user):
        owner = _member(workspace, project, MEMBER)
        a = _page(workspace, project, create_user, "a")
        hidden = _page(workspace, project, owner, "hidden", access=Page.PRIVATE_ACCESS)
        _page(workspace, project, create_user, "b")
        c = _page(workspace, project, create_user, "c")

        # all four tie at the default, so this move renumbers the group, hidden page included
        response = _reorder(session_client, workspace, project, c, after=str(a.id))

        assert _order(session_client, workspace, project) == ["a", "c", "b"]
        assert _order(_client(owner), workspace, project) == ["a", "c", "hidden", "b"]
        # nothing about the hidden page comes back
        assert set(response.json()) == {"id", "parent", "sort_order", "renumbered"}
        assert response.json()["renumbered"] is True
        assert str(hidden.id) not in response.content.decode()

    def test_owner_can_reorder_own_private_page(self, workspace, project, pages):
        owner = _member(workspace, project, MEMBER)
        mine = _page(workspace, project, owner, "mine", access=Page.PRIVATE_ACCESS)

        response = _reorder(_client(owner), workspace, project, mine, after=None)

        assert response.status_code == status.HTTP_200_OK
        assert _order(_client(owner), workspace, project)[0] == "mine"


@pytest.mark.contract
@pytest.mark.django_db
class TestInitialManualOrderMigration:
    """Migration 0126 freezes the order the list showed before manual ordering existed."""

    def _run_migration(self):
        from importlib import import_module

        from django.apps import apps

        import_module("plane.db.migrations.0126_page_initial_manual_order").freeze_current_page_order(apps, None)

    def test_existing_pages_keep_their_last_modified_first_order(
        self, session_client, workspace, project, pages, create_user
    ):
        child = _page(workspace, project, create_user, "child", parent=pages["a"])
        _page(workspace, project, create_user, "child-2", parent=pages["a"])
        # last modified: b, then a, then c
        base = timezone.now()
        for name, minutes_ago in (("b", 1), ("a", 2), ("c", 3)):
            Page.objects.filter(pk=pages[name].pk).update(updated_at=base - timedelta(minutes=minutes_ago))
        Page.objects.filter(pk=child.pk).update(updated_at=base)

        self._run_migration()

        assert _order(session_client, workspace, project) == ["b", "a", "c"]
        assert _order(session_client, workspace, project, parent=pages["a"]) == ["child", "child-2"]

    def test_order_no_longer_follows_later_edits(self, session_client, workspace, project, pages):
        self._run_migration()
        before = _order(session_client, workspace, project)

        Page.objects.filter(pk=pages[before[-1]].pk).update(updated_at=timezone.now() + timedelta(days=1))

        assert _order(session_client, workspace, project) == before
