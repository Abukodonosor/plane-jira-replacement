# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discord announcements for moved work items and pages.

A move is one card for the moved item (sub-items / child pages are counted), sent to the
channels of the new project and of the old one. A page that left its workspace is
announced in both workspaces, but the old workspace only learns that it left: not where
to, and without a link. Private pages are never announced.
"""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.bgtasks import discord_task as dt
from plane.bgtasks.discord import message as m
from plane.bgtasks.discord.kinds import MOVE_KINDS
from plane.db.models import (
    DiscordWebhook,
    Issue,
    Page,
    Project,
    ProjectMember,
    ProjectPage,
    State,
    Workspace,
    WorkspaceMember,
)
from plane.license.utils.encryption import encrypt_data

pytestmark = pytest.mark.unit

SITE = "https://plane.example.com"
TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"


@pytest.fixture
def world(db, workspace, create_user):
    workspace.name = "Energma"
    workspace.save()
    create_user.display_name = "marko"
    create_user.save()
    source = Project.objects.create(name="Site Board", identifier="SITE", workspace=workspace)
    target = Project.objects.create(name="Infra Board", identifier="INF", workspace=workspace)
    unrelated = Project.objects.create(name="Sales", identifier="SAL", workspace=workspace)
    for project in (source, target):
        ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
        State.objects.create(name="Todo", group="unstarted", default=True, project=project, workspace=workspace)
    other_ws = Workspace.objects.create(name="Partner", slug="partner", owner=create_user)
    WorkspaceMember.objects.create(workspace=other_ws, member=create_user, role=20)
    elsewhere = Project.objects.create(name="Partner Docs", identifier="PD", workspace=other_ws)
    ProjectMember.objects.create(project=elsewhere, member=create_user, workspace=other_ws, role=20)
    return {
        "ws": workspace,
        "other_ws": other_ws,
        "source": source,
        "target": target,
        "unrelated": unrelated,
        "elsewhere": elsewhere,
        "marko": create_user,
    }


def _hook(workspace, salt, projects=None, **flags):
    hook = DiscordWebhook.objects.create(
        workspace=workspace,
        name=salt,
        url_encrypted=encrypt_data(URL),
        url_hint="h",
        url_fingerprint=salt,
        all_projects=projects is None,
        **flags,
    )
    if projects:
        hook.projects.set(projects)
    return hook


def _page(project, owner, name="Launch plan", access=Page.PUBLIC_ACCESS):
    page = Page.objects.create(workspace=project.workspace, owned_by=owner, name=name, access=access)
    ProjectPage.objects.create(workspace=project.workspace, project=project, page=page)
    return page


def _embed(message):
    return message.payload["embeds"][0]


def _move(world, kind, entity, fingerprint_url, body):
    client = APIClient()
    client.force_authenticate(user=world["marko"])
    preview = client.post(fingerprint_url + "preview/", body, format="json")
    assert preview.status_code == 200, preview.data
    return client.post(fingerprint_url, {**body, "fingerprint": preview.data["fingerprint"]}, format="json")


class TestMovedWorkItemCard:
    def test_card_shows_new_key_old_key_origin_and_sub_items(self, world):
        issue = Issue.objects.create(name="Fix login", project=world["target"], workspace=world["ws"])
        activity = {
            "actor_id": str(world["marko"].id),
            "from_project_id": str(world["source"].id),
            "old_key": "SITE-7",
            "new_key": f"INF-{issue.sequence_id}",
            "sub_items": 2,
        }
        embed = _embed(m.build_message(m.WORK_ITEM_MOVED, issue.id, activity, SITE))
        assert embed["author"]["name"] == "🚚 marko moved a work item"
        assert embed["title"].startswith(f"INF-{issue.sequence_id}")
        lines = embed["description"].split("\n")
        assert lines[:3] == [
            f"**Key:** SITE-7 → INF-{issue.sequence_id}",
            "**From:** Site Board",
            "With 2 sub-items",
        ]
        assert m.WORK_ITEM_MOVED in MOVE_KINDS and m.WORK_ITEM_MOVED in m.COLORS

    def test_channels_of_old_and_new_project_hear_it_others_do_not(self, world):
        issue = Issue.objects.create(name="Fix login", project=world["target"], workspace=world["ws"])
        old = _hook(world["ws"], "old", projects=[world["source"]])
        new = _hook(world["ws"], "new", projects=[world["target"]])
        _hook(world["ws"], "unrelated", projects=[world["unrelated"]])
        _hook(world["ws"], "opted-out", projects=[world["target"]], on_work_item_moved=False)
        activity = {"from_project_id": str(world["source"].id)}

        targets = dt._targets(m.WORK_ITEM_MOVED, str(issue.id), activity, world["ws"].slug)

        assert {t[1] for t in targets} == {str(old.id), str(new.id)}


class TestMovedPageCard:
    def test_same_workspace_card(self, world):
        page = _page(world["target"], world["marko"])
        activity = {"actor_id": str(world["marko"].id), "from_project_id": str(world["source"].id), "child_pages": 1}
        embed = _embed(m.build_message(m.PAGE_MOVED, page.id, activity, SITE))
        assert embed["author"]["name"] == "🚚 marko moved a page"
        assert embed["url"].endswith(f"/projects/{world['target'].id}/pages/{page.id}/")
        assert embed["description"].split("\n")[:2] == ["**From:** Site Board", "With 1 child page"]

    def test_old_workspace_learns_only_that_it_left(self, world):
        page = _page(world["elsewhere"], world["marko"])
        activity = {"from_project_id": str(world["source"].id), "side": "source"}
        embed = _embed(m.build_message(m.PAGE_MOVED, page.id, activity, SITE))
        assert embed["author"]["name"] == "🚚 marko moved a page to another workspace"
        assert "url" not in embed
        assert "Partner" not in embed["description"]
        assert "**Space:** Energma" in embed["description"] and "**Project:** Site Board" in embed["description"]

    def test_new_workspace_card_names_where_it_came_from(self, world):
        page = _page(world["elsewhere"], world["marko"])
        activity = {"from_project_id": str(world["source"].id)}
        embed = _embed(m.build_message(m.PAGE_MOVED, page.id, activity, SITE))
        assert "**From:** Site Board (Energma)" in embed["description"]
        assert "**Space:** Partner" in embed["description"]

    def test_private_page_is_never_announced(self, world):
        page = _page(world["target"], world["marko"], access=Page.PRIVATE_ACCESS)
        assert m.build_message(m.PAGE_MOVED, page.id, {"from_project_id": str(world["source"].id)}, SITE) is None

    def test_targets_are_scoped_per_workspace(self, world):
        page = _page(world["elsewhere"], world["marko"])
        old = _hook(world["ws"], "old", projects=[world["source"]])
        new = _hook(world["other_ws"], "new", projects=[world["elsewhere"]])
        activity = {"from_project_id": str(world["source"].id)}

        in_old = dt._targets(m.PAGE_MOVED, str(page.id), {**activity, "side": "source"}, world["ws"].slug)
        in_new = dt._targets(m.PAGE_MOVED, str(page.id), activity, world["other_ws"].slug)

        assert [t[1] for t in in_old] == [str(old.id)]
        assert [t[1] for t in in_new] == [str(new.id)]


class TestMoveViewsQueueAnnouncements:
    def test_work_item_move_queues_one_event(self, world, django_capture_on_commit_callbacks):
        issue = Issue.objects.create(name="Fix login", project=world["source"], workspace=world["ws"])
        Issue.objects.create(name="Sub", project=world["source"], workspace=world["ws"], parent=issue)
        url = f"/api/workspaces/{world['ws'].slug}/projects/{world['source'].id}/issues/{issue.id}/move/"
        body = {"target_workspace_slug": world["ws"].slug, "target_project_id": str(world["target"].id)}

        with mock.patch.object(dt.discord_moved_event_task, "delay") as delay:
            with django_capture_on_commit_callbacks(execute=True):
                response = _move(world, m.WORK_ITEM_MOVED, issue, url, body)

        assert response.status_code == 200, response.data
        delay.assert_called_once()
        kind, event_id, activity, slug, _site = delay.call_args.args
        assert (kind, event_id, slug) == (m.WORK_ITEM_MOVED, str(issue.id), world["ws"].slug)
        assert activity["old_key"] == "SITE-1" and activity["new_key"] == response.data["key"]
        assert activity["sub_items"] == 1 and activity["from_project_id"] == str(world["source"].id)

    def test_page_move_to_other_workspace_queues_both_workspaces(self, world, django_capture_on_commit_callbacks):
        page = _page(world["source"], world["marko"])
        url = f"/api/workspaces/{world['ws'].slug}/projects/{world['source'].id}/pages/{page.id}/move/"
        body = {"target_workspace_slug": "partner", "target_project_id": str(world["elsewhere"].id)}

        with mock.patch.object(dt.discord_moved_event_task, "delay") as delay:
            with django_capture_on_commit_callbacks(execute=True):
                response = _move(world, m.PAGE_MOVED, page, url, body)

        assert response.status_code == 200, response.data
        calls = sorted((c.args[3], c.args[2].get("side")) for c in delay.call_args_list)
        assert calls == [("partner", None), (world["ws"].slug, "source")]
