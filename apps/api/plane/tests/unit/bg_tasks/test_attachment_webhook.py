# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Uploading a work item attachment sends an `issue_attachment` webhook to webhooks subscribed
to work items, with metadata only: never the storage key or a (presigned) URL."""

import json
from unittest import mock
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.webhook_task import webhook_activity
from plane.db.models import FileAsset, Issue, Project, ProjectMember, Webhook

pytestmark = pytest.mark.unit

STORAGE_KEY_MARKER = "do-not-leak"


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Supa", identifier="SUPA", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    return project


@pytest.fixture
def issue(project, workspace):
    return Issue.objects.create(name="Login page returns 500", project=project, workspace=workspace)


def _attachment(issue, *, is_uploaded=True, created_by=None):
    return FileAsset.objects.create(
        attributes={"name": "report.pdf", "type": "application/pdf", "size": 2048},
        asset=f"{issue.workspace_id}/{uuid4().hex}-{STORAGE_KEY_MARKER}.pdf",
        size=2048,
        workspace_id=issue.workspace_id,
        project_id=issue.project_id,
        issue_id=issue.id,
        entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        is_uploaded=is_uploaded,
        created_by=created_by,
    )


def _run_activity(type, issue, actor, current_instance):
    issue_activity(
        type=type,
        requested_data=None,
        current_instance=current_instance,
        issue_id=str(issue.id),
        actor_id=str(actor.id),
        project_id=str(issue.project_id),
        epoch=int(timezone.now().timestamp()),
        origin="https://plane.example.com",
    )


class TestAttachmentWebhookTrigger:
    @mock.patch("plane.bgtasks.issue_activities_task.webhook_activity.delay")
    def test_uploaded_attachment_queues_webhook(self, delay, issue, create_user, workspace):
        attachment = _attachment(issue)
        _run_activity("attachment.activity.created", issue, create_user, json.dumps({"id": str(attachment.id)}))

        delay.assert_called_once()
        kwargs = delay.call_args.kwargs
        assert kwargs["event"] == "issue_attachment"
        assert kwargs["verb"] == "created"
        assert kwargs["event_id"] == str(attachment.id)
        assert kwargs["slug"] == workspace.slug
        assert kwargs["actor_id"] == str(create_user.id)
        assert kwargs["current_site"] == "https://plane.example.com"

    @mock.patch("plane.bgtasks.issue_activities_task.webhook_activity.delay")
    def test_deleted_attachment_sends_nothing(self, delay, issue, create_user):
        attachment = _attachment(issue)
        _run_activity("attachment.activity.deleted", issue, create_user, json.dumps({"id": str(attachment.id)}))
        delay.assert_not_called()

    @pytest.mark.parametrize("current_instance", [None, "", "not json", json.dumps({}), json.dumps({"id": "x"})])
    @mock.patch("plane.bgtasks.issue_activities_task.webhook_activity.delay")
    def test_missing_or_bad_attachment_id_sends_nothing(self, delay, issue, create_user, current_instance):
        _run_activity("attachment.activity.created", issue, create_user, current_instance)
        delay.assert_not_called()


class TestAttachmentWebhookPayload:
    @mock.patch("plane.bgtasks.webhook_task.webhook_send_task.delay")
    def test_goes_only_to_work_item_webhooks_with_metadata_only(self, send, issue, create_user, workspace):
        attachment = _attachment(issue, created_by=create_user)
        subscribed = Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/a", issue=True)
        Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/b", issue_comment=True)
        Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/c", issue=True, is_active=False)

        webhook_activity(
            event="issue_attachment",
            verb="created",
            field=None,
            old_value=None,
            new_value=None,
            actor_id=str(create_user.id),
            slug=workspace.slug,
            current_site="https://plane.example.com",
            event_id=str(attachment.id),
            old_identifier=None,
            new_identifier=None,
        )

        send.assert_called_once()
        kwargs = send.call_args.kwargs
        assert kwargs["webhook_id"] == subscribed.id
        assert kwargs["event"] == "issue_attachment"
        data = kwargs["event_data"]
        assert str(data["id"]) == str(attachment.id)
        assert data["name"] == "report.pdf"
        assert data["type"] == "application/pdf"
        assert data["size"] == 2048
        assert str(data["issue"]) == str(issue.id)
        assert data["issue_detail"]["name"] == "Login page returns 500"
        assert data["issue_detail"]["project_detail"]["identifier"] == "SUPA"
        assert data["workspace_detail"]["slug"] == workspace.slug
        assert str(kwargs["activity"]["actor"]["id"]) == str(create_user.id)

        assert "asset" not in data and "asset_url" not in data
        serialized = json.dumps(data, default=str)
        assert STORAGE_KEY_MARKER not in serialized
        assert "/api/assets/" not in serialized
        assert "X-Amz-" not in serialized


@pytest.mark.contract
class TestUploadFlowSendsWebhook:
    @mock.patch("plane.app.views.issue.attachment.get_asset_object_metadata.delay")
    @mock.patch("plane.app.views.issue.attachment.issue_activity.delay")
    @mock.patch("plane.bgtasks.issue_activities_task.webhook_activity.delay")
    def test_app_upload_completion_announces_once(
        self, webhook_delay, activity_delay, _metadata, issue, create_user, workspace
    ):
        attachment = _attachment(issue, is_uploaded=False, created_by=create_user)
        client = APIClient()
        client.force_authenticate(user=create_user)
        url = (
            f"/api/assets/v2/workspaces/{workspace.slug}/projects/{issue.project_id}"
            f"/issues/{issue.id}/attachments/{attachment.id}/"
        )

        assert client.patch(url, {}, format="json").status_code == 204
        # Marking it uploaded a second time must not announce it again.
        assert client.patch(url, {}, format="json").status_code == 204
        activity_delay.assert_called_once()

        # Run the queued activity task for real; it must queue the webhook.
        issue_activity(**activity_delay.call_args.kwargs)
        webhook_delay.assert_called_once()
        assert webhook_delay.call_args.kwargs["event_id"] == str(attachment.id)
