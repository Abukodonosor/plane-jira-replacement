# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Resolve an old link (old key, or old project + id) to where the item is now.

The answer depends only on whether the caller may see the item **where it is now**:
membership of the old project is not required (they may have left it) and is not
enough (the item may have gone somewhere they can't see). A caller who can't see it
gets the same 404 as for a link that never existed.
"""

from plane.app.permissions import ROLE, visible_issue_q
from plane.db.models import Issue, MovedEntity, Page, Project, ProjectMember, ProjectPage, WorkspaceMember

from .common import MoveError

NOT_FOUND = MoveError("not_found", "Not found.", status=404)


def _split_key(identifier):
    project_identifier, _, number = (identifier or "").rpartition("-")
    if not project_identifier or not number.isdigit():
        raise NOT_FOUND
    return project_identifier, int(number)


def _in_workspace(user, workspace_id):
    return WorkspaceMember.objects.filter(member=user, workspace_id=workspace_id, is_active=True).exists()


def resolve_issue(user, slug, identifier=None, project_id=None, issue_id=None):
    moves = MovedEntity.objects.filter(entity_type=MovedEntity.EntityType.ISSUE, from_workspace__slug=slug)
    if identifier:
        project_identifier, number = _split_key(identifier)
        project = Project.objects.filter(workspace__slug=slug, identifier__iexact=project_identifier).first()
        if project is None:
            raise NOT_FOUND
        move = moves.filter(from_project=project, from_sequence_id=number).first()
    elif project_id and issue_id:
        move = moves.filter(from_project_id=project_id, entity_id=issue_id).first()
    else:
        raise NOT_FOUND
    if move is None:
        raise NOT_FOUND

    issue = (
        Issue.objects.filter(pk=move.entity_id, project__archived_at__isnull=True)
        .filter(visible_issue_q(user))
        .select_related("project", "workspace")
        .distinct()
        .first()
    )
    if issue is None or not _in_workspace(user, issue.workspace_id):
        raise NOT_FOUND
    return {
        "kind": "issue",
        "id": str(issue.id),
        "workspace_slug": issue.workspace.slug,
        "project_id": str(issue.project_id),
        "project_identifier": issue.project.identifier,
        "sequence_id": issue.sequence_id,
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
    }


def resolve_page(user, slug, project_id, page_id):
    if not project_id or not page_id:
        raise NOT_FOUND
    if not MovedEntity.objects.filter(
        entity_type=MovedEntity.EntityType.PAGE,
        from_workspace__slug=slug,
        from_project_id=project_id,
        entity_id=page_id,
    ).exists():
        raise NOT_FOUND

    page = Page.objects.filter(pk=page_id, archived_at__isnull=True).first()
    link = (
        ProjectPage.objects.filter(page_id=page_id, project__archived_at__isnull=True)
        .select_related("project", "workspace")
        .first()
    )
    if page is None or link is None or not _in_workspace(user, link.workspace_id):
        raise NOT_FOUND

    # The rules ProjectPagePermission applies to reading a page.
    membership = ProjectMember.objects.filter(member=user, project_id=link.project_id, is_active=True).first()
    if membership is None:
        raise NOT_FOUND
    is_owner = page.owned_by_id == user.id
    if page.access == Page.PRIVATE_ACCESS and not is_owner:
        raise NOT_FOUND
    if membership.role == ROLE.GUEST.value and not is_owner and not link.project.guest_view_all_features:
        raise NOT_FOUND
    return {
        "kind": "page",
        "id": str(page.id),
        "workspace_slug": link.workspace.slug,
        "project_id": str(link.project_id),
    }
