# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discord notifications for pages: new public pages, page comments and resolved threads.
Private, archived or deleted pages are never announced."""

import html
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.bgtasks import discord_task as dt
from plane.bgtasks.discord import message as m
from plane.db.models import (
    DiscordWebhook,
    Page,
    PageComment,
    PageCommentMention,
    Project,
    ProjectMember,
    ProjectPage,
    User,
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
    ana = User.objects.create(email="ana@example.com", username="ana", display_name="ana")
    project = Project.objects.create(name="Site Board", identifier="SITE", workspace=workspace, created_by=create_user)
    other = Project.objects.create(name="Infra Board", identifier="INF", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    page = Page.objects.create(workspace=workspace, owned_by=create_user, name="Launch plan", access=Page.PUBLIC_ACCESS)
    ProjectPage.objects.create(workspace=workspace, project=project, page=page)
    return {"workspace": workspace, "project": project, "other": other, "page": page, "marko": create_user, "ana": ana}


def _comment(world, text="Looks good", actor=None, **fields):
    return PageComment.objects.create(
        page=world["page"],
        project=world["project"],
        actor=actor or world["ana"],
        comment_html=f"<p>{html.escape(text)}</p>",
        **fields,
    )


def _embed(message):
    return message.payload["embeds"][0]


def _rows(embed):
    return [line for line in embed["description"].split("\n") if line.startswith("**")]


class TestPageCards:
    def test_new_page(self, world):
        msg = m.build_message(m.PAGE_CREATED, world["page"].id, {"actor_id": str(world["marko"].id)}, SITE)
        embed = _embed(msg)
        assert embed["author"]["name"] == "📄 marko created a page"
        assert embed["title"] == "📄 Launch plan"
        assert embed["url"] == (
            f"{SITE}/{world['workspace'].slug}/projects/{world['project'].id}/pages/{world['page'].id}/"
        )
        assert _rows(embed) == ["**Space:** Energma", "**Project:** Site Board", "**Owner:** marko"]
        assert msg.payload["allowed_mentions"] == {"parse": []}

    def test_untitled_page(self, world):
        world["page"].name = ""
        world["page"].save()
        assert _embed(m.build_message(m.PAGE_CREATED, world["page"].id, {}, SITE))["title"] == "📄 Untitled"

    @pytest.mark.parametrize(
        "change",
        [
            {"access": Page.PRIVATE_ACCESS},
            {"archived_at": timezone.now().date()},
            {"deleted_at": timezone.now()},
        ],
    )
    def test_private_archived_or_deleted_pages_are_never_announced(self, world, change):
        comment = _comment(world)
        Page.all_objects.filter(pk=world["page"].pk).update(**change)
        assert m.build_message(m.PAGE_CREATED, world["page"].id, {}, SITE) is None
        assert m.build_message(m.PAGE_COMMENT_CREATED, comment.id, {}, SITE) is None

    def test_comment_with_anchor_and_mentions(self, world):
        comment = _comment(world, "@everyone please check <@123456789012345678> & co", anchor_text="Q1 launch date")
        PageCommentMention.objects.create(
            comment=comment, mentioned_user=world["marko"], project=world["project"], workspace=world["workspace"]
        )
        embed = _embed(m.build_message(m.PAGE_COMMENT_CREATED, comment.id, {}, SITE))
        lines = embed["description"].split("\n")
        assert embed["author"]["name"] == "💬 ana commented on a page"
        assert lines[0] == "On: “Q1 launch date”"
        assert lines[1].startswith("> ") and "@everyone" not in lines[1] and "<@1" not in lines[1]
        assert "& co" in lines[1]
        assert "**Mentioned:** marko" in lines
        assert lines[-3:] == ["**Space:** Energma", "**Project:** Site Board", "**Owner:** marko"]

    def test_reply_is_marked(self, world):
        thread = _comment(world, "First")
        reply = _comment(world, "Second", parent=thread)
        assert _embed(m.build_message(m.PAGE_COMMENT_CREATED, reply.id, {}, SITE))["description"].startswith(
            "↳ reply in a thread"
        )

    def test_removed_comment_is_not_announced(self, world):
        comment = _comment(world, removed_at=timezone.now())
        assert m.build_message(m.PAGE_COMMENT_CREATED, comment.id, {}, SITE) is None

    def test_resolved_thread(self, world):
        thread = _comment(world, "Fix the date", resolved_at=timezone.now(), resolved_by=world["marko"])
        embed = _embed(m.build_message(m.PAGE_COMMENT_RESOLVED, thread.id, {}, SITE))
        assert embed["author"]["name"] == "✅ marko resolved a comment"
        assert embed["description"].startswith("> Fix the date")

    def test_reopened_before_sending_is_not_announced(self, world):
        thread = _comment(world, "Fix the date")
        assert m.build_message(m.PAGE_COMMENT_RESOLVED, thread.id, {}, SITE) is None


class TestPageDispatch:
    def _hook(self, world, salt, **kwargs):
        return DiscordWebhook.objects.create(
            workspace=world["workspace"],
            name=salt,
            url_encrypted=encrypt_data(URL),
            url_hint="h",
            url_fingerprint=salt,
            **kwargs,
        )

    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    def test_page_events_respect_project_and_event_filters(self, delay, world):
        everything = self._hook(world, "all")
        site = self._hook(world, "site", all_projects=False)
        site.projects.set([world["project"]])
        self._hook(world, "infra", all_projects=False).projects.set([world["other"]])
        self._hook(world, "no pages", on_page_created=False)

        dt.discord_page_event_task(
            m.PAGE_CREATED, str(world["page"].id), str(world["marko"].id), world["workspace"].slug
        )

        assert sorted(c.args[1] for c in delay.call_args_list) == sorted([str(everything.id), str(site.id)])
        assert {c.args[2] for c in delay.call_args_list} == {m.PAGE_CREATED}

    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    def test_unknown_kinds_are_ignored(self, delay, world):
        self._hook(world, "all")
        dt.discord_page_event_task("status_changed", str(world["page"].id), None, world["workspace"].slug)
        delay.assert_not_called()


@pytest.mark.contract
class TestPageViewsQueueEvents:
    def _client(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    @mock.patch("plane.app.views.page.base.queue_page_event")
    def test_creating_a_public_page_queues_it_and_a_private_one_does_not(self, queue, world):
        client = self._client(world["marko"])
        url = f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}/pages/"
        public = client.post(url, {"name": "Public", "access": Page.PUBLIC_ACCESS}, format="json")
        private = client.post(url, {"name": "Private", "access": Page.PRIVATE_ACCESS}, format="json")
        assert public.status_code == 201 and private.status_code == 201
        assert queue.call_count == 1
        assert queue.call_args.args[:2] == (m.PAGE_CREATED, Page.objects.get(name="Public").pk)

    @mock.patch("plane.app.views.page.comment.queue_page_event")
    def test_commenting_and_resolving_queue_events(self, queue, world):
        client = self._client(world["marko"])
        base = (
            f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}"
            f"/pages/{world['page'].id}/comments/"
        )
        created = client.post(base, {"comment_html": "<p>Ship it</p>", "comment_json": {}}, format="json")
        assert created.status_code == 201, created.data
        thread_id = created.json()["id"]
        assert client.post(f"{base}{thread_id}/resolve/").status_code == 200
        # Resolving an already resolved thread changes nothing and sends nothing.
        assert client.post(f"{base}{thread_id}/resolve/").status_code == 200
        kinds = [c.args[0] for c in queue.call_args_list]
        assert kinds == [m.PAGE_COMMENT_CREATED, m.PAGE_COMMENT_RESOLVED]
