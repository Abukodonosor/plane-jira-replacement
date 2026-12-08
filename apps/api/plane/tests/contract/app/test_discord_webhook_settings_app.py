# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace settings → Discord notifications API, and Discord URLs on workspace webhooks."""

import json
from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.app.serializers.discord_webhook import EVENT_FIELDS
from plane.bgtasks.discord.sender import DeliveryResult
from plane.db.models import DiscordWebhook, Project, User, Webhook, Workspace, WorkspaceMember
from plane.license.utils.encryption import decrypt_data

pytestmark = pytest.mark.contract

TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"
URL2 = URL.replace("123456789012345678", "223456789012345678")


@pytest.fixture
def project(db, workspace, create_user):
    return Project.objects.create(name="Supa", identifier="SUPA", workspace=workspace, created_by=create_user)


def _base(workspace):
    return f"/api/workspaces/{workspace.slug}/discord-webhooks/"


def _create(client, workspace, **overrides):
    body = {"name": "Team channel", "url": URL, **overrides}
    return client.post(_base(workspace), body, format="json")


def _member_client(workspace, role):
    user = User.objects.create(email=f"role{role}@example.com", username=f"role{role}")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestAccess:
    @pytest.mark.parametrize("role", [15, 5])
    def test_non_admins_cannot_list_or_create(self, workspace, role):
        client = _member_client(workspace, role)
        assert client.get(_base(workspace)).status_code == 403
        assert _create(client, workspace).status_code == 403
        assert DiscordWebhook.objects.count() == 0

    def test_other_workspaces_are_out_of_reach(self, session_client, workspace, create_user):
        other_owner = User.objects.create(email="o@example.com", username="o")
        other = Workspace.objects.create(name="Other", owner=other_owner, slug="other-ws")
        WorkspaceMember.objects.create(workspace=other, member=other_owner, role=20)
        hook = DiscordWebhook.objects.create(
            workspace=other, name="x", url_encrypted="x", url_hint="h", url_fingerprint="f"
        )
        assert session_client.get(_base(other)).status_code == 403
        assert session_client.get(f"{_base(workspace)}{hook.id}/").status_code == 404
        assert session_client.delete(f"{_base(workspace)}{hook.id}/").status_code == 404


class TestCrud:
    def test_create_stores_url_encrypted_and_never_returns_it(self, session_client, workspace):
        response = _create(session_client, workspace)
        assert response.status_code == 201, response.data
        data = response.json()
        assert "url" not in data and TOKEN not in json.dumps(data)
        assert data["url_hint"] == "https://discord.com/api/webhooks/123456789012345678/****"
        assert data["all_projects"] is True and data["is_active"] is True
        hook = DiscordWebhook.objects.get(pk=data["id"])
        assert TOKEN not in hook.url_encrypted
        assert decrypt_data(hook.url_encrypted) == URL
        listed = session_client.get(_base(workspace)).json()
        assert TOKEN not in json.dumps(listed)

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/webhook",
            URL.replace("https", "http"),
            URL.replace("discord.com", "discordapp.com"),
            URL + "?x=1",
            "https://discord.com/channels/1/2",
        ],
    )
    def test_only_discord_webhook_urls(self, session_client, workspace, url):
        response = _create(session_client, workspace, url=url)
        assert response.status_code == 400
        assert url not in json.dumps(response.json())

    def test_duplicate_url_is_rejected(self, session_client, workspace):
        assert _create(session_client, workspace).status_code == 201
        assert _create(session_client, workspace, name="Again").status_code == 400

    def test_projects_must_belong_to_the_workspace(self, session_client, workspace, project, create_user):
        other_owner = User.objects.create(email="p@example.com", username="p")
        other = Workspace.objects.create(name="Other", owner=other_owner, slug="other-ws-2")
        foreign = Project.objects.create(name="Foreign", identifier="FOR", workspace=other, created_by=other_owner)
        response = _create(session_client, workspace, all_projects=False, projects=[str(foreign.id)])
        assert response.status_code == 400
        assert _create(session_client, workspace, all_projects=False, projects=[]).status_code == 400
        ok = _create(session_client, workspace, all_projects=False, projects=[str(project.id)])
        assert ok.status_code == 201 and ok.json()["projects"] == [str(project.id)]

    def test_at_least_one_event(self, session_client, workspace):
        off = {name: False for name in EVENT_FIELDS}
        assert _create(session_client, workspace, **off).status_code == 400
        # Any single event is enough, pages included.
        assert _create(session_client, workspace, **{**off, "on_page_comment_created": True}).status_code == 201

    def test_edit_without_url_keeps_it_and_new_url_resets_status(self, session_client, workspace):
        hook_id = _create(session_client, workspace).json()["id"]
        DiscordWebhook.objects.filter(pk=hook_id).update(last_delivery_status="failed", last_delivery_error="x")
        url = f"{_base(workspace)}{hook_id}/"

        response = session_client.patch(url, {"name": "Renamed", "is_active": False}, format="json")
        assert response.status_code == 200
        hook = DiscordWebhook.objects.get(pk=hook_id)
        assert hook.name == "Renamed" and hook.is_active is False
        assert decrypt_data(hook.url_encrypted) == URL and hook.last_delivery_status == "failed"

        assert session_client.patch(url, {"url": URL2}, format="json").status_code == 200
        hook.refresh_from_db()
        assert decrypt_data(hook.url_encrypted) == URL2 and hook.last_delivery_status == ""

    def test_delete(self, session_client, workspace):
        hook_id = _create(session_client, workspace).json()["id"]
        assert session_client.delete(f"{_base(workspace)}{hook_id}/").status_code == 204
        assert session_client.get(_base(workspace)).json() == []


class TestSendTestMessage:
    @mock.patch("plane.bgtasks.discord_task.post_message", return_value=DeliveryResult(ok=True, status_code=200))
    def test_success_is_reported_and_recorded(self, post, session_client, workspace):
        hook_id = _create(session_client, workspace).json()["id"]
        response = session_client.post(f"{_base(workspace)}{hook_id}/test/")
        assert response.status_code == 200 and response.json()["ok"] is True
        assert response.json()["last_delivery_status"] == "success"
        url, payload = post.call_args.args[:2]
        assert url == URL and payload["allowed_mentions"] == {"parse": []}

    @mock.patch(
        "plane.bgtasks.discord_task.post_message",
        return_value=DeliveryResult(ok=False, status_code=404, error="Discord says this webhook does not exist"),
    )
    def test_failure_is_reported_without_the_url(self, _post, session_client, workspace):
        hook_id = _create(session_client, workspace).json()["id"]
        response = session_client.post(f"{_base(workspace)}{hook_id}/test/")
        assert response.status_code == 502
        body = json.dumps(response.json())
        assert "does not exist" in body and TOKEN not in body

    def test_members_cannot_send_tests(self, session_client, workspace):
        hook_id = _create(session_client, workspace).json()["id"]
        client = _member_client(workspace, 15)
        assert client.post(f"{_base(workspace)}{hook_id}/test/").status_code == 403


class TestWorkspaceWebhookDiscordUrl:
    # The SSRF check resolves the host; the test container has no network.
    @mock.patch("plane.app.serializers.webhook.validate_url")
    def test_discord_url_is_masked_and_round_trips(self, _ssrf, session_client, workspace):
        response = session_client.post(
            f"/api/workspaces/{workspace.slug}/webhooks/", {"url": URL, "issue": True}, format="json"
        )
        assert response.status_code == 201, response.data
        assert TOKEN not in json.dumps(response.json())
        hook_id = response.json()["id"]
        detail = session_client.get(f"/api/workspaces/{workspace.slug}/webhooks/{hook_id}/").json()
        assert detail["url"].endswith("/****")
        # The settings page sends the (masked) URL back on every update.
        updated = session_client.patch(
            f"/api/workspaces/{workspace.slug}/webhooks/{hook_id}/",
            {"url": detail["url"], "is_active": False},
            format="json",
        )
        assert updated.status_code == 200, updated.data
        assert Webhook.objects.get(pk=hook_id).url == URL

    def test_other_discord_urls_are_rejected(self, session_client, workspace):
        response = session_client.post(
            f"/api/workspaces/{workspace.slug}/webhooks/", {"url": "https://discord.com/channels/1/2"}, format="json"
        )
        assert response.status_code == 400
