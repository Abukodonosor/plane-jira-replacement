# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Who gets a Discord message for which event, retries, and where outcomes are recorded."""

import logging
from unittest import mock

import pytest
from celery.exceptions import Retry

from plane.bgtasks import discord_task as dt
from plane.bgtasks.discord import message as m
from plane.bgtasks.discord.message import DiscordMessage
from plane.bgtasks.discord.sender import DeliveryResult
from plane.bgtasks.webhook_task import webhook_activity
from plane.db.models import DiscordWebhook, Issue, IssueComment, Project, Webhook, WebhookLog, Workspace
from plane.license.utils.encryption import encrypt_data
from plane.utils.discord_webhook import discord_webhook_fingerprint, mask_discord_webhook_url

pytestmark = pytest.mark.unit

TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"


def _hook(workspace, url=URL, **kwargs):
    return DiscordWebhook.objects.create(
        workspace=workspace,
        name=kwargs.pop("name", "Team"),
        url_encrypted=encrypt_data(url),
        url_hint=mask_discord_webhook_url(url),
        url_fingerprint=discord_webhook_fingerprint(url + kwargs.pop("salt", "")),
        **kwargs,
    )


@pytest.fixture
def setup(db, workspace, create_user):
    project = Project.objects.create(name="Supa", identifier="SUPA", workspace=workspace, created_by=create_user)
    other = Project.objects.create(name="Infra", identifier="INF", workspace=workspace, created_by=create_user)
    issue = Issue.objects.create(name="Bug", project=project, workspace=workspace)
    return {"workspace": workspace, "project": project, "other": other, "issue": issue, "user": create_user}


def _change(setup, kind=None, field="state", old="Todo", new="Doing"):
    return {
        "kind": kind or m.STATUS_CHANGED,
        "issue_id": str(setup["issue"].id),
        "field": field,
        "verb": "updated",
        "old": old,
        "new": new,
        "old_id": None,
        "new_id": None,
    }


def _dispatch(setup, changes=None):
    dt.dispatch_event(
        m.WORK_ITEM_ACTIVITY,
        setup["issue"].id,
        {"actor_id": str(setup["user"].id), "changes": changes or [_change(setup)]},
        setup["workspace"].slug,
        "https://plane.example.com",
    )


class TestDispatch:
    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    def test_filters_by_active_event_and_project(self, delay, setup, create_user):
        ws = setup["workspace"]
        everything = _hook(ws, name="all", salt="1")
        selected = _hook(ws, name="selected", salt="2", all_projects=False)
        selected.projects.set([setup["project"]])
        _hook(ws, name="other project", salt="3", all_projects=False).projects.set([setup["other"]])
        _hook(ws, name="paused", salt="4", is_active=False)
        _hook(ws, name="no status", salt="5", on_status_changed=False)
        outsider = Workspace.objects.create(name="Other", owner=create_user, slug="other-ws")
        _hook(outsider, name="other workspace", salt="6")

        _dispatch(setup)

        targets = sorted(call.args[1] for call in delay.call_args_list)
        assert targets == sorted([str(everything.id), str(selected.id)])
        assert all(call.args[0] == dt.TARGET_DISCORD_WEBHOOK for call in delay.call_args_list)
        assert all(URL not in repr(call) and TOKEN not in repr(call) for call in delay.call_args_list)

    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    def test_each_target_gets_only_the_changes_it_follows(self, delay, setup):
        ws = setup["workspace"]
        everything = _hook(ws, name="all", salt="1")
        status_only = _hook(ws, name="status only", salt="2", on_work_item_updated=False)
        _hook(ws, name="nothing of this", salt="3", on_status_changed=False, on_work_item_updated=False)
        status = _change(setup)
        priority = _change(setup, m.WORK_ITEM_UPDATED, "priority", "low", "high")

        _dispatch(setup, [status, priority])

        by_target = {c.args[1]: c.args[4]["changes"] for c in delay.call_args_list}
        assert by_target == {str(everything.id): [status, priority], str(status_only.id): [status]}
        assert {c.args[2] for c in delay.call_args_list} == {m.WORK_ITEM_ACTIVITY}


class TestWorkspaceWebhookWithDiscordUrl:
    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    @mock.patch("plane.bgtasks.webhook_task.webhook_send_task.delay")
    def test_webhook_events_never_go_to_discord(self, send_json, send_discord, setup):
        """Field events of the webhook pipeline are JSON for ordinary webhooks; Discord URLs get
        their messages from the activity feed instead, so nothing arrives twice."""
        Webhook.objects.create(workspace=setup["workspace"], url=URL, issue=True)
        plain = Webhook.objects.create(workspace=setup["workspace"], url="https://hooks.example.com/x", issue=True)
        for field in ("state_id", "description_html"):
            webhook_activity(
                event="issue",
                verb="updated",
                field=field,
                old_value=None,
                new_value=None,
                actor_id=str(setup["user"].id),
                slug=setup["workspace"].slug,
                current_site="https://plane.example.com",
                event_id=str(setup["issue"].id),
                old_identifier=None,
                new_identifier=None,
            )
        assert [c.kwargs["webhook_id"] for c in send_json.call_args_list] == [plain.id, plain.id]
        send_discord.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.discord_notify_task.delay")
    def test_gets_formatted_messages_following_its_switches(self, send_discord, setup):
        hook = Webhook.objects.create(workspace=setup["workspace"], url=URL, issue=True, issue_comment=False)
        Webhook.objects.create(workspace=setup["workspace"], url="https://hooks.example.com/x", issue=True)
        _dispatch(setup)
        assert [c.args[:3] for c in send_discord.call_args_list] == [
            (dt.TARGET_WEBHOOK, str(hook.id), m.WORK_ITEM_ACTIVITY)
        ]
        comment = IssueComment.objects.create(
            issue=setup["issue"], project=setup["project"], workspace=setup["workspace"], comment_html="<p>hi</p>"
        )
        send_discord.reset_mock()
        dt.dispatch_event(m.COMMENT_CREATED, comment.id, {}, setup["workspace"].slug, None)
        send_discord.assert_not_called()  # comments are switched off on that webhook
        Webhook.objects.filter(pk=hook.pk).update(issue_comment=True)
        dt.dispatch_event(m.COMMENT_CREATED, comment.id, {}, setup["workspace"].slug, None)
        assert send_discord.call_count == 1


class TestDelivery:
    def _run(self, setup, target, target_id, retries=0):
        task = dt.discord_notify_task
        task.request.retries = retries
        return task.run(target, str(target_id), "status_changed", str(setup["issue"].id), {}, None)

    @pytest.fixture(autouse=True)
    def no_redis(self):
        redis = mock.Mock()
        redis.pttl.return_value = -2
        with mock.patch("plane.bgtasks.discord_task.redis_instance", return_value=redis):
            yield redis

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": []}))
    @mock.patch("plane.bgtasks.discord_task.post_message", return_value=DeliveryResult(ok=True, status_code=200))
    def test_success_is_recorded(self, post, _build, setup):
        hook = _hook(setup["workspace"])
        self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        hook.refresh_from_db()
        assert hook.last_delivery_status == "success" and hook.last_delivery_error == ""
        assert post.call_args.args[0] == URL

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": []}))
    @mock.patch(
        "plane.bgtasks.discord_task.post_message",
        return_value=DeliveryResult(ok=False, status_code=429, retry_after=3.0, bucket_reset_after=3.0, error="429"),
    )
    def test_rate_limit_retries_later_and_remembers_the_bucket(self, _post, _build, setup, no_redis):
        hook = _hook(setup["workspace"])
        with pytest.raises(Retry):
            self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        no_redis.set.assert_called_once()
        assert no_redis.set.call_args.kwargs["px"] == 3000

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": []}))
    @mock.patch(
        "plane.bgtasks.discord_task.post_message",
        return_value=DeliveryResult(ok=False, status_code=429, retry_after=3.0, error="429"),
    )
    def test_rate_limit_waits_have_a_larger_budget_than_failures(self, _post, _build, setup):
        """A burst (bulk edit) waits for Discord's bucket instead of being dropped after 5 tries."""
        hook = _hook(setup["workspace"])
        with pytest.raises(Retry):
            self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id, retries=dt.MAX_RETRIES + 3)
        self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id, retries=dt.MAX_RATE_LIMIT_WAITS)
        hook.refresh_from_db()
        assert hook.last_delivery_status == "failed"

    @mock.patch("plane.bgtasks.discord_task.post_message")
    def test_waits_for_an_empty_bucket_before_sending(self, post, setup, no_redis):
        no_redis.pttl.return_value = 2500
        hook = _hook(setup["workspace"])
        with pytest.raises(Retry):
            self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        post.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": []}))
    @mock.patch(
        "plane.bgtasks.discord_task.post_message",
        return_value=DeliveryResult(ok=False, status_code=404, error="Discord says this webhook does not exist"),
    )
    def test_permanent_failure_is_recorded_without_the_url(self, _post, _build, setup, caplog):
        hook = _hook(setup["workspace"])
        with caplog.at_level(logging.DEBUG):
            self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        hook.refresh_from_db()
        assert hook.last_delivery_status == "failed"
        assert "does not exist" in hook.last_delivery_error
        assert TOKEN not in caplog.text and TOKEN not in hook.last_delivery_error

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": []}))
    @mock.patch(
        "plane.bgtasks.discord_task.post_message",
        return_value=DeliveryResult(ok=False, status_code=502, retry_after=15.0, error="502"),
    )
    def test_gives_up_after_the_last_retry(self, _post, _build, setup):
        hook = _hook(setup["workspace"])
        self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id, retries=dt.MAX_RETRIES)
        hook.refresh_from_db()
        assert hook.last_delivery_status == "failed"

    @mock.patch("plane.bgtasks.discord_task.post_message")
    def test_paused_target_sends_nothing(self, post, setup):
        hook = _hook(setup["workspace"], is_active=False)
        self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        post.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.post_message")
    def test_unreadable_stored_url_asks_to_enter_it_again(self, post, setup):
        hook = _hook(setup["workspace"])
        DiscordWebhook.objects.filter(pk=hook.pk).update(url_encrypted="garbage")
        self._run(setup, dt.TARGET_DISCORD_WEBHOOK, hook.id)
        hook.refresh_from_db()
        assert "Enter it again" in hook.last_delivery_error
        post.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.build_message", return_value=DiscordMessage({"embeds": [{"title": "t"}]}))
    @mock.patch("plane.bgtasks.discord_task.post_message", return_value=DeliveryResult(ok=True, status_code=200))
    def test_workspace_webhook_delivery_is_logged_without_the_url(self, _post, _build, setup):
        hook = Webhook.objects.create(workspace=setup["workspace"], url=URL, issue=True)
        self._run(setup, dt.TARGET_WEBHOOK, hook.id)
        log = WebhookLog.objects.get(webhook=hook.id)
        assert log.response_status == "200"
        assert TOKEN not in log.request_headers + log.request_body + log.response_body


class FakeRedis:
    def __init__(self):
        self.data = {}

    def set(self, key, value, ex=None, px=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value.encode() if isinstance(value, str) else value
        return True

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        self.data.pop(key, None)

    def exists(self, key):
        return int(key in self.data)


class TestDebounce:
    """Autosaves re-arm one pending message; only the last one, once quiet, is sent."""

    @pytest.fixture
    def redis(self):
        fake = FakeRedis()
        with mock.patch("plane.bgtasks.discord_task.redis_instance", return_value=fake):
            yield fake

    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    @mock.patch("plane.bgtasks.discord_task.discord_debounced_event_task.apply_async")
    def test_only_the_last_of_a_burst_is_sent(self, apply_async, dispatch, redis, setup):
        for _ in range(3):
            dt.debounce_event("description:x:y", 120, m.DESCRIPTION_UPDATED, setup["issue"].id, {}, "ws", None)
        assert [c.kwargs["countdown"] for c in apply_async.call_args_list] == [120, 120, 120]
        for call in apply_async.call_args_list:
            dt.discord_debounced_event_task(*call.kwargs["args"])
        assert dispatch.call_count == 1
        assert dispatch.call_args.args[:2] == (m.DESCRIPTION_UPDATED, str(setup["issue"].id))

    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    @mock.patch("plane.bgtasks.discord_task.discord_debounced_event_task.apply_async")
    def test_a_page_is_announced_as_new_only_once(self, apply_async, dispatch, redis, setup):
        for _ in range(2):  # named, then made private and public again, say
            dt.debounce_event("page-created:p", 60, m.PAGE_CREATED, setup["issue"].id, {}, "ws", None)
            dt.discord_debounced_event_task(*apply_async.call_args.kwargs["args"])
        assert dispatch.call_count == 1

    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_description_edits_are_debounced_per_work_item_and_author(self, debounce, dispatch, setup):
        issue, user = setup["issue"], setup["user"]
        dt.dispatch_issue_activity(
            "issue.activity.updated",
            [],
            '{"description_html": "<p>new</p>"}',
            '{"description_html": "<p>old</p>"}',
            issue.id,
            user.id,
            setup["workspace"].slug,
            None,
        )
        dispatch.assert_not_called()
        key, delay, kind, event_id = debounce.call_args.args[:4]
        assert (key, delay, kind, event_id) == (
            f"description:{issue.id}:{user.id}",
            dt.DESCRIPTION_DEBOUNCE,
            m.DESCRIPTION_UPDATED,
            str(issue.id),
        )

    @mock.patch("plane.bgtasks.discord_task.debounce_event")
    def test_an_unchanged_description_is_not_an_edit(self, debounce, setup):
        same = '{"description_html": "<p>same</p>"}'
        dt.dispatch_issue_activity(
            "issue.activity.updated", [], same, same, setup["issue"].id, setup["user"].id, "ws", None
        )
        debounce.assert_not_called()

    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    @mock.patch("plane.bgtasks.discord_task.discord_debounced_event_task.apply_async")
    def test_page_removed_before_its_announcement_stays_silent(self, apply_async, dispatch, redis, setup):
        dt.debounce_event("page-created:p1", 60, m.PAGE_CREATED, "p1", {}, "ws", None)
        dt.discord_page_event_task(m.PAGE_DELETED, "p1", None, "ws", verb="archived")
        dispatch.assert_not_called()
        dt.discord_debounced_event_task(*apply_async.call_args.kwargs["args"])  # the pending one fires
        dispatch.assert_not_called()
        # An announced page's archive is announced.
        dt.discord_page_event_task(m.PAGE_DELETED, "p2", None, "ws", verb="archived")
        assert dispatch.call_args.args[:2] == (m.PAGE_DELETED, "p2")
