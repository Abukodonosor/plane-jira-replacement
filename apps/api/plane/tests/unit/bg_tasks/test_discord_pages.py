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

    @pytest.mark.parametrize("name", ["", "   "])
    def test_untitled_page_is_never_announced(self, world, name):
        Page.objects.filter(pk=world["page"].pk).update(name=name)
        for kind in (m.PAGE_CREATED, m.PAGE_UPDATED):
            assert m.build_message(kind, world["page"].id, {}, SITE) is None
        assert m.build_message(m.PAGE_DELETED, world["page"].id, {"verb": "deleted"}, SITE) is None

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

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_creating_a_public_page_queues_it_and_a_private_one_does_not(
        self, debounce, world, django_capture_on_commit_callbacks
    ):
        client = self._client(world["marko"])
        url = f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}/pages/"
        with django_capture_on_commit_callbacks(execute=True):
            public = client.post(url, {"name": "Public", "access": Page.PUBLIC_ACCESS}, format="json")
            private = client.post(url, {"name": "Private", "access": Page.PRIVATE_ACCESS}, format="json")
        assert public.status_code == 201 and private.status_code == 201
        assert debounce.call_count == 1
        key, _delay, kind, page_id = debounce.call_args.args[:4]
        assert (key, kind, page_id) == (f"page-created:{public.json()['id']}", m.PAGE_CREATED, public.json()["id"])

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


class TestPageLifecycleCards:
    def test_new_and_updated_pages_show_an_excerpt(self, world):
        Page.objects.filter(pk=world["page"].pk).update(description_stripped="Goals &amp; scope @here " + "x" * 500)
        created = _embed(m.build_message(m.PAGE_CREATED, world["page"].id, {"actor_id": str(world["ana"].id)}, SITE))
        updated = _embed(m.build_message(m.PAGE_UPDATED, world["page"].id, {"actor_id": str(world["ana"].id)}, SITE))
        assert created["author"]["name"] == "📄 ana created a page"
        assert updated["author"]["name"] == "📝 ana updated a page"
        for embed in (created, updated):
            first = embed["description"].split("\n")[0]
            assert first.startswith("> Goals & scope") and "@here" not in first and first.endswith("…")

    def test_archived_restored_deleted(self, world):
        actor = {"actor_id": str(world["marko"].id)}
        page = world["page"]
        Page.objects.filter(pk=page.pk).update(archived_at=timezone.now().date())
        archived = m.build_message(m.PAGE_DELETED, page.id, {**actor, "verb": "archived"}, SITE)
        assert _embed(archived)["author"]["name"] == "📦 marko archived a page"
        # Restored meanwhile: the "archived" message is stale and not sent.
        Page.objects.filter(pk=page.pk).update(archived_at=None)
        assert m.build_message(m.PAGE_DELETED, page.id, {**actor, "verb": "archived"}, SITE) is None
        restored = m.build_message(m.PAGE_DELETED, page.id, {**actor, "verb": "restored"}, SITE)
        assert _embed(restored)["author"]["name"] == "♻️ marko restored a page"
        page.delete()
        deleted = _embed(m.build_message(m.PAGE_DELETED, page.id, {**actor, "verb": "deleted"}, SITE))
        assert deleted["author"]["name"] == "🗑️ marko deleted a page"
        assert deleted["title"] == "📄 Launch plan"
        assert m.event_project_ids(m.PAGE_DELETED, page.id) == [world["project"].id]

    def test_private_page_deletion_is_not_announced(self, world):
        Page.objects.filter(pk=world["page"].pk).update(access=Page.PRIVATE_ACCESS)
        world["page"].refresh_from_db()
        world["page"].delete()
        assert m.build_message(m.PAGE_DELETED, world["page"].id, {"verb": "deleted"}, SITE) is None

    def test_reply_headline(self, world):
        thread = _comment(world, "First")
        reply = _comment(world, "Second", parent=thread)
        assert _embed(m.build_message(m.PAGE_COMMENT_CREATED, reply.id, {}, SITE))["author"]["name"] == (
            "💬 ana replied on a page"
        )


@pytest.mark.contract
class TestPageSavesAreDebounced:
    """Which page saves announce what. `debounce_event` is mocked: its own behaviour is tested
    in test_discord_task."""

    @pytest.fixture
    def client(self, world):
        client = APIClient()
        client.force_authenticate(user=world["marko"])
        return client

    def _url(self, world, page, suffix=""):
        return f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}/pages/{page.id}/{suffix}"

    def _untitled(self, world, access=Page.PUBLIC_ACCESS):
        page = Page.objects.create(workspace=world["workspace"], owned_by=world["marko"], name="", access=access)
        ProjectPage.objects.create(workspace=world["workspace"], project=world["project"], page=page)
        return page

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_untitled_page_is_announced_once_named(self, debounce, client, world, django_capture_on_commit_callbacks):
        page = self._untitled(world)
        with django_capture_on_commit_callbacks(execute=True):
            assert (
                client.patch(self._url(world, page), {"description_html": "<p>draft</p>"}, format="json").status_code
                == 200
            )
        debounce.assert_not_called()  # still Untitled
        with django_capture_on_commit_callbacks(execute=True):
            assert client.patch(self._url(world, page), {"name": "R"}, format="json").status_code == 200
        assert [c.args[:3] for c in debounce.call_args_list] == [
            (f"page-created:{page.id}", dt.PAGE_CREATED_DEBOUNCE, m.PAGE_CREATED)
        ]

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_typing_the_title_pushes_the_announcement_back(
        self, debounce, client, world, django_capture_on_commit_callbacks
    ):
        """While the "new page" message waits, further saves re-arm it: the title that is posted
        is the finished one, and no "updated" message follows the "created" one."""
        page = self._untitled(world)
        redis = mock.Mock()
        redis.exists.side_effect = lambda key: key == f"discord:debounce:page-created:{page.id}" and debounce.called
        with mock.patch("plane.bgtasks.discord_task.redis_instance", return_value=redis):
            for name in ("R", "Ro", "Roadmap"):
                with django_capture_on_commit_callbacks(execute=True):
                    client.patch(self._url(world, page), {"name": name}, format="json")
        assert {c.args[2] for c in debounce.call_args_list} == {m.PAGE_CREATED}
        assert debounce.call_count == 3

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_editing_a_named_page_is_one_debounced_update_per_author(
        self, debounce, client, world, django_capture_on_commit_callbacks
    ):
        page = world["page"]
        with django_capture_on_commit_callbacks(execute=True):
            client.patch(self._url(world, page), {"description_html": "<p>new text</p>"}, format="json")
        key, delay, kind = debounce.call_args.args[:3]
        assert (key, delay, kind) == (
            f"page-updated:{page.id}:{world['marko'].id}",
            dt.PAGE_UPDATE_DEBOUNCE,
            m.PAGE_UPDATED,
        )

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_private_pages_say_nothing(self, debounce, client, world, django_capture_on_commit_callbacks):
        page = self._untitled(world, access=Page.PRIVATE_ACCESS)
        with django_capture_on_commit_callbacks(execute=True):
            client.patch(self._url(world, page), {"name": "Secret"}, format="json")
        debounce.assert_not_called()
        with django_capture_on_commit_callbacks(execute=True):
            assert (
                client.post(
                    self._url(world, page, "access/"), {"access": Page.PUBLIC_ACCESS}, format="json"
                ).status_code
                == 204
            )
        assert [c.args[2] for c in debounce.call_args_list] == [m.PAGE_CREATED]  # now public: new to the channel

    @mock.patch("plane.app.views.page.base.queue_page_event")
    def test_archive_restore_delete_are_queued(self, queue, client, world):
        page = world["page"]
        assert client.post(self._url(world, page, "archive/")).status_code == 200
        assert client.delete(self._url(world, page, "archive/")).status_code == 204
        assert client.post(self._url(world, page, "archive/")).status_code == 200
        assert client.delete(self._url(world, page)).status_code == 204
        assert [(c.args[0], c.kwargs.get("verb")) for c in queue.call_args_list] == [
            (m.PAGE_DELETED, "archived"),
            (m.PAGE_DELETED, "restored"),
            (m.PAGE_DELETED, "archived"),
            (m.PAGE_DELETED, "deleted"),
        ]


@pytest.mark.contract
class TestLiveServerSaves:
    """The live (collaboration) server persists page content with PATCH .../description/ as the
    editing user. Only a real change of a page that already had content is an edit."""

    @pytest.fixture
    def client(self, world):
        client = APIClient()
        client.force_authenticate(user=world["ana"])
        ProjectMember.objects.create(
            project=world["project"], member=world["ana"], workspace=world["workspace"], role=15
        )
        return client

    def _store(self, client, world, html_text):
        import base64

        url = (
            f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}"
            f"/pages/{world['page'].id}/description/"
        )
        payload = {
            "description_binary": base64.b64encode(b"\x01\x02\x03\x04yjs-update").decode(),
            "description_html": html_text,
            "description_json": {},
        }
        return client.patch(url, payload, format="json")

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_first_load_conversion_and_unchanged_stores_say_nothing(
        self, debounce, client, world, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            # No binary yet: the live server converts the HTML on first load and stores it.
            assert self._store(client, world, "<p>Same</p>").status_code == 200
            assert self._store(client, world, "<p>Same</p>").status_code == 200  # nothing changed
        debounce.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_an_edit_is_one_debounced_update_per_page_and_author(
        self, debounce, client, world, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            self._store(client, world, "<p>v1</p>")  # first load: binary created
            self._store(client, world, "<p>v2</p>")
            self._store(client, world, "<p>v3</p>")
        keys = {c.args[0] for c in debounce.call_args_list}
        assert keys == {f"page-updated:{world['page'].id}:{world['ana'].id}"}
        assert {c.args[2] for c in debounce.call_args_list} == {m.PAGE_UPDATED}


class TestRenamingANamedPage:
    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    @mock.patch("plane.bgtasks.discord_task.discord_debounced_event_task.apply_async")
    def test_rename_is_announced_with_the_old_and_new_title(self, apply_async, dispatch, world):
        from plane.tests.unit.bg_tasks.test_discord_task import FakeRedis

        page = world["page"]
        redis = FakeRedis()
        with mock.patch("plane.bgtasks.discord_task.redis_instance", return_value=redis):
            redis.set(f"discord:page-announced:{page.id}", "1")
            # Two quick renames: the message shows the title from before the burst.
            for old, new in (("Launch plan", "Launch plan v2"), ("Launch plan v2", "Launch plan 2027")):
                Page.objects.filter(pk=page.pk).update(name=new)
                dt._page_saved(str(page.id), str(world["marko"].id), "ws", SITE, True, True, old)
            assert apply_async.call_count == 2
            for call in apply_async.call_args_list:
                dt.discord_debounced_event_task(*call.kwargs["args"])
        assert dispatch.call_count == 1
        kind, page_id, activity = dispatch.call_args.args[:3]
        assert (kind, activity["old_name"]) == (m.PAGE_UPDATED, "Launch plan")
        embed = _embed(m.build_message(kind, page_id, activity, SITE))
        assert embed["author"]["name"] == "📝 marko updated a page"
        assert embed["description"].split("\n")[0] == "**Title:** Launch plan → Launch plan 2027"


@pytest.mark.contract
class TestDuplicate:
    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    @mock.patch("plane.app.views.page.base.copy_s3_objects_of_description_and_assets.delay")
    def test_public_copy_is_announced_as_a_new_page(self, _copy, debounce, world, django_capture_on_commit_callbacks):
        client = APIClient()
        client.force_authenticate(user=world["marko"])
        url = (
            f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}"
            f"/pages/{world['page'].id}/duplicate/"
        )
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(url)
        assert response.status_code in (200, 201), response.content
        copy = Page.objects.get(name="Launch plan (Copy)")
        assert [c.args[:3] for c in debounce.call_args_list] == [
            (f"page-created:{copy.id}", dt.PAGE_CREATED_DEBOUNCE, m.PAGE_CREATED)
        ]
