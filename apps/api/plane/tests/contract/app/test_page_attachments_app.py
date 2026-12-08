# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Contract tests for page attachments: a file follows its page's visibility, and the generic
asset routes never serve it.
"""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from plane.db.models import FileAsset, Page, Project, ProjectMember, ProjectPage, WorkspaceMember
from plane.tests.factories import UserFactory

ADMIN, MEMBER, GUEST = 20, 15, 5


@pytest.fixture(autouse=True)
def _no_storage():
    with (
        mock.patch("plane.app.views.page.attachment.S3Storage") as storage,
        mock.patch("plane.app.views.page.attachment.get_asset_object_metadata"),
    ):
        storage.return_value.generate_presigned_url.return_value = "https://files.example/x"
        storage.return_value.generate_presigned_post.return_value = {"url": "u", "fields": {}}
        yield


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _member(workspace, project, role):
    user = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=role)
    return user


@pytest.fixture
def setup(workspace):
    project = Project.objects.create(workspace=workspace, name="p", identifier="PA")
    owner = _member(workspace, project, MEMBER)
    other = _member(workspace, project, ADMIN)

    def page(access, **fields):
        created = Page.objects.create(workspace=workspace, owned_by=owner, access=access, name="pg", **fields)
        ProjectPage.objects.create(workspace=workspace, project=project, page=created)
        return created

    return workspace, project, owner, other, page


def _url(workspace, project, page, pk=None):
    url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/{page.id}/attachments/"
    return f"{url}{pk}/" if pk else url


def _upload(user, workspace, project, page, **data):
    body = {"name": "notes.txt", "type": "text/plain", "size": 10, **data}
    return _client(user).post(_url(workspace, project, page), body, format="json")


@pytest.mark.django_db
def test_private_page_files_are_only_the_owners(setup):
    workspace, project, owner, other, make = setup
    page = make(Page.PRIVATE_ACCESS)
    pk = _upload(owner, workspace, project, page).data["asset_id"]
    assert _client(owner).patch(_url(workspace, project, page, pk)).status_code == 204
    assert _client(owner).get(_url(workspace, project, page, pk)).status_code == 302

    assert _client(other).get(_url(workspace, project, page)).status_code == 404
    assert _client(other).get(_url(workspace, project, page, pk)).status_code == 404
    assert _upload(other, workspace, project, page).status_code == 404
    assert _client(other).delete(_url(workspace, project, page, pk)).status_code == 404


@pytest.mark.django_db
def test_generic_asset_routes_do_not_serve_page_attachments(setup):
    workspace, project, owner, other, make = setup
    page = make(Page.PRIVATE_ACCESS)
    pk = _upload(owner, workspace, project, page).data["asset_id"]
    FileAsset.objects.filter(pk=pk).update(is_uploaded=True)
    base = f"/api/assets/v2/workspaces/{workspace.slug}"
    for url in (
        f"{base}/{pk}/",
        f"{base}/download/{pk}/",
        f"{base}/projects/{project.id}/{pk}/",
        f"{base}/projects/{project.id}/download/{pk}/",
    ):
        assert _client(other).get(url).status_code == 403, url
    assert _client(other).delete(f"{base}/projects/{project.id}/{pk}/").status_code == 403


@pytest.mark.django_db
def test_types_and_write_rules(setup):
    workspace, project, owner, _, make = setup
    page = make(Page.PUBLIC_ACCESS)
    guest = _member(workspace, project, GUEST)
    assert _upload(owner, workspace, project, page, name="a.zip", type="application/zip").status_code == 200
    # any type is accepted; SVG is stored as plain binary so it is never rendered
    assert _upload(owner, workspace, project, page, name="a.svg", type="image/svg+xml").status_code == 200
    assert _upload(owner, workspace, project, page, size=10**12).status_code == 400
    assert _upload(guest, workspace, project, page).status_code in (403, 404)
    assert _upload(owner, workspace, project, make(Page.PUBLIC_ACCESS, is_locked=True)).status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name,declared,stored",
    [
        ("shot.png", "image/png", "image/png"),
        ("page.html", "text/html", "application/octet-stream"),
        ("logo.svg", "image/svg+xml", "application/octet-stream"),
        ("tool.exe", "application/x-msdownload", "application/octet-stream"),
        (
            "budget.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
        ),
        ("blob.bin", "", "application/octet-stream"),
        ("weird", "text/html; charset=utf-8\r\nX-Evil: 1", "application/octet-stream"),
    ],
)
def test_any_file_type_is_stored_with_a_safe_type(setup, name, declared, stored):
    workspace, project, owner, _, make = setup
    page = make(Page.PUBLIC_ACCESS)
    with mock.patch("plane.app.views.page.attachment.S3Storage") as storage:
        storage.return_value.generate_presigned_post.return_value = {"url": "u", "fields": {}}
        response = _upload(owner, workspace, project, page, name=name, type=declared)
    assert response.status_code == 200, response.data
    assert storage.return_value.generate_presigned_post.call_args.kwargs["file_type"] == stored
    asset = FileAsset.objects.get(pk=response.json()["asset_id"])
    # the label never carries header-like junk
    assert "\n" not in asset.attributes["type"] and ";" not in asset.attributes["type"]


@pytest.mark.django_db
def test_size_limit_is_the_configured_one(setup, settings):
    workspace, project, owner, _, make = setup
    page = make(Page.PUBLIC_ACCESS)
    settings.FILE_SIZE_LIMIT = 20 * 1024 * 1024
    assert _upload(owner, workspace, project, page, size=15 * 1024 * 1024).status_code == 200
    response = _upload(owner, workspace, project, page, size=21 * 1024 * 1024)
    assert response.status_code == 400 and "20 MB" in response.json()["error"]
    assert _upload(owner, workspace, project, page, size=0).status_code == 400
