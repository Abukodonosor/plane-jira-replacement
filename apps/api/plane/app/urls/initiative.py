# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.app.views import (
    InitiativeEndpoint,
    InitiativeEpicEndpoint,
    InitiativeEpicSearchEndpoint,
    InitiativeProjectEndpoint,
)


urlpatterns = [
    path("workspaces/<str:slug>/initiatives/", InitiativeEndpoint.as_view(), name="initiatives"),
    path("workspaces/<str:slug>/initiatives/<uuid:pk>/", InitiativeEndpoint.as_view(), name="initiatives"),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:pk>/projects/",
        InitiativeProjectEndpoint.as_view(),
        name="initiative-projects",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:pk>/projects/<uuid:project_id>/",
        InitiativeProjectEndpoint.as_view(),
        name="initiative-projects",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:pk>/epics/",
        InitiativeEpicEndpoint.as_view(),
        name="initiative-epics",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:pk>/epics/search/",
        InitiativeEpicSearchEndpoint.as_view(),
        name="initiative-epic-search",
    ),
    path(
        "workspaces/<str:slug>/initiatives/<uuid:pk>/epics/<uuid:epic_id>/",
        InitiativeEpicEndpoint.as_view(),
        name="initiative-epics",
    ),
]
