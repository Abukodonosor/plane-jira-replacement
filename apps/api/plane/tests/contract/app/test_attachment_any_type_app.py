# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Work item attachments accept any file type (also what comments attach), store everything
but safe images as plain binary, and enforce the configured size limit with a clear error."""

from unittest import mock

import pytest

from plane.db.models import FileAsset, Issue, Project, ProjectMember

pytestmark = pytest.mark.contract

OCTET = "application/octet-stream"
CASES = [
    ("shot.png", "image/png", "image/png"),
    ("budget.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", OCTET),
    ("archive.zip", "application/zip", OCTET),
    ("tool.exe", "application/x-msdownload", OCTET),
    ("page.html", "text/html", OCTET),
    ("logo.svg", "image/svg+xml", OCTET),
    ("data.bin", "", OCTET),
]


@pytest.fixture
def issue(db, workspace, create_user):
    project = Project.objects.create(name="Supa", identifier="SUPA", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    return Issue.objects.create(name="Bug", project=project, workspace=workspace)


def _app_url(issue):
    return (
        f"/api/assets/v2/workspaces/{issue.workspace.slug}/projects/{issue.project_id}/issues/{issue.id}/attachments/"
    )


def _api_url(issue):
    return f"/api/v1/workspaces/{issue.workspace.slug}/projects/{issue.project_id}/work-items/{issue.id}/attachments/"


@pytest.fixture
def storage():
    with (
        mock.patch("plane.app.views.issue.attachment.S3Storage") as app_storage,
        mock.patch("plane.api.views.issue.S3Storage") as api_storage,
    ):
        for s in (app_storage, api_storage):
            s.return_value.generate_presigned_post.return_value = {"url": "u", "fields": {}}
        yield {"app": app_storage, "api": api_storage}


class TestAppUpload:
    @pytest.mark.parametrize("name,declared,stored", CASES)
    def test_any_type_is_accepted_and_stored_safely(self, session_client, issue, storage, name, declared, stored):
        response = session_client.post(_app_url(issue), {"name": name, "type": declared, "size": 100}, format="json")
        assert response.status_code == 200, response.data
        assert storage["app"].return_value.generate_presigned_post.call_args.kwargs["file_type"] == stored
        asset = FileAsset.objects.get(pk=response.json()["asset_id"])
        assert asset.attributes["name"] == name

    def test_configured_size_limit(self, session_client, issue, storage, settings):
        settings.FILE_SIZE_LIMIT = 20 * 1024 * 1024
        ok = session_client.post(_app_url(issue), {"name": "a.zip", "type": "application/zip", "size": 15 * 2**20})
        too_big = session_client.post(_app_url(issue), {"name": "a.zip", "type": "application/zip", "size": 21 * 2**20})
        empty = session_client.post(_app_url(issue), {"name": "a.zip", "type": "application/zip", "size": 0})
        assert ok.status_code == 200
        assert too_big.status_code == 400 and "20 MB" in too_big.json()["error"]
        assert empty.status_code == 400


class TestPublicApiUpload:
    @pytest.mark.parametrize("name,declared,stored", CASES)
    def test_any_type_is_accepted_and_stored_safely(self, api_key_client, issue, storage, name, declared, stored):
        response = api_key_client.post(_api_url(issue), {"name": name, "type": declared, "size": 100}, format="json")
        assert response.status_code == 200, response.data
        assert storage["api"].return_value.generate_presigned_post.call_args.kwargs["file_type"] == stored

    def test_configured_size_limit(self, api_key_client, issue, storage, settings):
        settings.FILE_SIZE_LIMIT = 20 * 1024 * 1024
        response = api_key_client.post(
            _api_url(issue), {"name": "a.zip", "type": "application/zip", "size": 21 * 2**20}, format="json"
        )
        assert response.status_code == 400 and "20 MB" in response.json()["error"]
