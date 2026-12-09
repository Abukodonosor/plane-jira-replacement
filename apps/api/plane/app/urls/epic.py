# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# The paths mirror the work item ones because the web services build both from the same
# template, swapping "issues" for "epics". An epic's comments, activity, reactions, links,
# subscription and attachments are those of the underlying issue, so the work item views
# serve them unchanged.

from django.urls import path

from plane.app.views import (
    EpicDetailEndpoint,
    EpicIssuesEndpoint,
    EpicProgressEndpoint,
    EpicViewSet,
    IssueActivityEndpoint,
    IssueAttachmentV2Endpoint,
    IssueCommentViewSet,
    IssueLinkViewSet,
    IssueReactionViewSet,
    IssueSubscriberViewSet,
)

EPICS = "workspaces/<str:slug>/projects/<uuid:project_id>/epics"
EPIC = EPICS + "/<uuid:issue_id>"

urlpatterns = [
    path(f"{EPICS}/", EpicViewSet.as_view({"get": "list", "post": "create"}), name="project-epics"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/epics-detail/",
        EpicDetailEndpoint.as_view(),
        name="project-epics-detail",
    ),
    path(f"{EPICS}/progress/", EpicProgressEndpoint.as_view(), name="project-epics-progress"),
    path(
        f"{EPICS}/<uuid:pk>/",
        EpicViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="project-epic",
    ),
    path(f"{EPICS}/<uuid:epic_id>/progress/", EpicProgressEndpoint.as_view(), name="project-epic-progress"),
    path(f"{EPIC}/issues/", EpicIssuesEndpoint.as_view(), name="project-epic-issues"),
    path(f"{EPIC}/history/", IssueActivityEndpoint.as_view(), name="project-epic-history"),
    path(
        f"{EPIC}/comments/",
        IssueCommentViewSet.as_view({"get": "list", "post": "create"}),
        name="project-epic-comment",
    ),
    path(
        f"{EPIC}/comments/<uuid:pk>/",
        IssueCommentViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="project-epic-comment",
    ),
    path(
        f"{EPIC}/reactions/",
        IssueReactionViewSet.as_view({"get": "list", "post": "create"}),
        name="project-epic-reactions",
    ),
    path(
        f"{EPIC}/reactions/<str:reaction_code>/",
        IssueReactionViewSet.as_view({"delete": "destroy"}),
        name="project-epic-reactions",
    ),
    path(
        f"{EPIC}/links/",
        IssueLinkViewSet.as_view({"get": "list", "post": "create"}),
        name="project-epic-links",
    ),
    path(
        f"{EPIC}/links/<uuid:pk>/",
        IssueLinkViewSet.as_view({"patch": "partial_update", "delete": "destroy"}),
        name="project-epic-links",
    ),
    path(
        f"{EPIC}/subscribe/",
        IssueSubscriberViewSet.as_view({"get": "subscription_status", "post": "subscribe", "delete": "unsubscribe"}),
        name="project-epic-subscribers",
    ),
    path(
        f"assets/v2/{EPIC}/attachments/",
        IssueAttachmentV2Endpoint.as_view(),
        name="project-epic-attachments",
    ),
    path(
        f"assets/v2/{EPIC}/attachments/<uuid:pk>/",
        IssueAttachmentV2Endpoint.as_view(),
        name="project-epic-attachments",
    ),
]
