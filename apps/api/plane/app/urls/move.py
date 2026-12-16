# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.app.views import (
    IssueMoveEndpoint,
    IssueMovePreviewEndpoint,
    MovedEntityResolveEndpoint,
    MoveTargetsEndpoint,
    PageMoveEndpoint,
    PageMovePreviewEndpoint,
)

urlpatterns = [
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>/move/preview/",
        IssueMovePreviewEndpoint.as_view(),
        name="issue-move-preview",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>/move/",
        IssueMoveEndpoint.as_view(),
        name="issue-move",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/pages/<uuid:page_id>/move/preview/",
        PageMovePreviewEndpoint.as_view(),
        name="page-move-preview",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/pages/<uuid:page_id>/move/",
        PageMoveEndpoint.as_view(),
        name="page-move",
    ),
    path("workspaces/<str:slug>/move-targets/", MoveTargetsEndpoint.as_view(), name="move-targets"),
    path(
        "workspaces/<str:slug>/moved-items/resolve/",
        MovedEntityResolveEndpoint.as_view(),
        name="moved-items-resolve",
    ),
]
