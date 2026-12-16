# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Move a project page, with its child pages, to another project, in the same
workspace or in another one.

Like work items, pages move in place: the page keeps its id, and its project link,
comments, labels and assets are rewritten to the target. The old URL (old workspace,
old project id + page id) resolves to the new place through ``MovedEntity``.

Unlike work items, pages may leave their workspace: a page carries no workspace-wide
links of its own (types, initiatives, relations), so every row of the tree can be
re-pointed. Mentions inside the page of work items, cycles, modules or pages of the old
workspace stay as they are; the preview warns about them.
"""

# Django imports
from django.db import transaction

# Module imports
from plane.app.permissions import ROLE
from plane.db.models import (
    DeployBoard,
    FileAsset,
    MovedEntity,
    Page,
    PageComment,
    PageCommentEdit,
    PageCommentMention,
    PageCommentThreadEvent,
    PageLabel,
    PageLog,
    PageVersion,
    Project,
    ProjectMember,
    ProjectPage,
    UserFavorite,
    UserRecentVisit,
)

from .common import (
    MAX_MOVE_ITEMS,
    LabelMapper,
    MoveError,
    Plan,
    display_name,
    source_role,
    resolve_target,
)

# Rows that follow a moved page: project and workspace rewritten.
FOLLOWING_ROWS = [
    (PageComment, "page_id"),
    (PageCommentEdit, "comment__page_id"),
    (PageCommentMention, "comment__page_id"),
    (PageCommentThreadEvent, "thread__page_id"),
    (FileAsset, "page_id"),
]

# Every relation that points at Page, and how the move treats it (see the completeness test).
PAGE_REFERENCES = {
    "db.ProjectPage.page": "the source link is re-pointed at the target project",
    "db.PageComment.page": "follows",
    "db.FileAsset.page": "follows",
    "db.PageLabel.page": "labels mapped by name, unmatched dropped",
    "db.Page.parent": "tree: child pages move along, a parent outside the tree is dropped",
    "db.PageLog.page": "workspace re-pointed when the page leaves its workspace",
    "db.PageVersion.page": "workspace re-pointed when the page leaves its workspace",
}

# Every relation that points at PageComment (see the completeness test).
PAGE_COMMENT_REFERENCES = {
    "db.PageComment.parent": "replies are comments of the same page",
    "db.PageCommentEdit.comment": "follows",
    "db.PageCommentMention.comment": "follows",
    "db.PageCommentThreadEvent.thread": "follows",
}

# Rows that hang off a page with a workspace but no project: re-pointed only when the
# page leaves its workspace.
WORKSPACE_ROWS = [
    (Page, "pk"),
    (PageLabel, "page_id"),
    (PageLog, "page_id"),
    (PageVersion, "page_id"),
]

# PageLog entries that point at something else in the workspace (as opposed to the
# page's own content such as images and to-dos).
CROSS_REFERENCE_LOGS = ["issue", "cycle", "module", "back_link", "forward_link", "page_mention"]


def _page_in_project(page_id, project_id, slug=None):
    queryset = Page.objects.filter(
        pk=page_id, project_pages__project_id=project_id, project_pages__deleted_at__isnull=True
    )
    if slug is not None:
        queryset = queryset.filter(workspace__slug=slug)
    return queryset.first()


def _load_source(user, slug, project_id, page_id, lock=False):
    """The page to move, if the user may move it.

    The rule follows archive and delete: the page's owner or a project ADMIN, never a
    GUEST. A private page is its owner's alone, so for anyone else it does not exist (404).
    """
    role = source_role(user, slug, project_id)
    page = _page_in_project(page_id, project_id, slug)
    if page is None or role is None:
        raise MoveError("not_found", "Page not found.", status=404)
    if lock:
        page = Page.objects.select_for_update().get(pk=page.pk)

    is_owner = page.owned_by_id == user.id
    if page.access == Page.PRIVATE_ACCESS and not is_owner:
        raise MoveError("not_found", "Page not found.", status=404)
    if role < ROLE.MEMBER.value:
        guest_can_see = is_owner or Project.objects.filter(pk=project_id, guest_view_all_features=True).exists()
        if not guest_can_see:
            raise MoveError("not_found", "Page not found.", status=404)
        raise MoveError("source_forbidden", "Guests can't move pages.", status=403)
    if not is_owner and role < ROLE.ADMIN.value:
        raise MoveError("source_forbidden", "Only the page owner or a project admin can move this page.", status=403)
    if page.archived_at is not None:
        raise MoveError("archived", "Restore the page before moving it.")
    return page


def _collect_tree(user, root, project_id):
    """The root and the child pages that move with it, breadth first, and the child
    pages that stay behind: private pages of other people, which the user can't see and
    so can't move. Those stay in the source project as top-level pages, with their own
    children."""
    pages, left_behind = [root], []
    frontier, seen = [root.id], {root.id}
    while frontier:
        children = list(
            Page.objects.filter(
                parent_id__in=frontier,
                project_pages__project_id=project_id,
                project_pages__deleted_at__isnull=True,
            )
            .exclude(pk__in=seen)
            .distinct()
            .order_by("sort_order", "created_at")
        )
        frontier = []
        for child in children:
            seen.add(child.id)
            if child.access == Page.PRIVATE_ACCESS and child.owned_by_id != user.id:
                left_behind.append(child)
                continue
            pages.append(child)
            frontier.append(child.id)
        if len(pages) > MAX_MOVE_ITEMS:
            raise MoveError("too_many", f"A move is limited to {MAX_MOVE_ITEMS} pages including child pages.")
    return pages, left_behind


def plan_page_move(user, slug, project_id, page_id, target_workspace_slug, target_project_id, lock=False):
    root = _load_source(user, slug, project_id, page_id, lock=lock)
    source = Project.objects.select_related("workspace").get(pk=project_id)
    target = resolve_target(user, source, target_workspace_slug, target_project_id).project
    other_workspace = source.workspace_id != target.workspace_id

    pages, left_behind = _collect_tree(user, root, project_id)
    ids = [page.id for page in pages]
    if lock:
        list(Page.objects.select_for_update().filter(pk__in=ids).order_by("id").values_list("id", flat=True))
        pages, left_behind = _collect_tree(user, root, project_id)
        ids = [page.id for page in pages]

    if ProjectPage.objects.filter(page_id__in=ids, project_id=target.id).exists():
        raise MoveError("already_in_target", "A page in this tree is already in the target project.")
    # A page shared with other projects belongs to all of them; it can change project
    # within the workspace, but taking it to another workspace would take it from them.
    if other_workspace and ProjectPage.objects.filter(page_id__in=ids).exclude(project_id=source.id).exists():
        raise MoveError(
            "linked_to_other_projects",
            "A page in this tree is also part of other projects, so it stays in this workspace.",
        )

    labels = LabelMapper(target)
    dropped, label_changes, warnings = [], [], []
    label_data = {}

    if root.parent_id:
        parent = Page.all_objects.filter(pk=root.parent_id).first()
        # A parent the user can't see is not named.
        visible = parent and (parent.access == Page.PUBLIC_ACCESS or parent.owned_by_id == user.id)
        dropped.append({"item": root.name, "type": "parent", "name": parent.name if visible else ""})

    for row in PageLabel.objects.filter(page_id__in=ids).select_related("label", "page").order_by("created_at"):
        mapped = labels.map(row.label)
        label_changes.append({"item": row.page.name, "from": row.label.name, "to": mapped.name if mapped else None})
        label_data[str(row.id)] = str(mapped.id) if mapped else None

    if DeployBoard.objects.filter(entity_name="page", entity_identifier__in=ids).exists():
        dropped.append({"item": root.name, "type": "published", "name": ""})

    target_members = set(
        ProjectMember.objects.filter(project_id=target.id, is_active=True).values_list("member_id", flat=True)
    )
    for page in pages:
        if page.owned_by_id not in target_members:
            warnings.append({"item": page.name, "type": "owner_without_access", "name": display_name(page.owned_by)})

    if left_behind:
        # No names and no count: these are other people's private pages.
        warnings.append({"item": root.name, "type": "hidden_children_stay", "name": ""})

    if other_workspace and PageLog.objects.filter(page_id__in=ids, entity_name__in=CROSS_REFERENCE_LOGS).exists():
        warnings.append({"item": root.name, "type": "references_stay", "name": source.workspace.name})

    summary = {
        "kind": "page",
        "source": {
            "workspace_slug": source.workspace.slug,
            "workspace_name": source.workspace.name,
            "project_id": str(source.id),
        },
        "target": {
            "workspace_slug": target.workspace.slug,
            "workspace_name": target.workspace.name,
            "project_id": str(target.id),
            "project_identifier": target.identifier,
            "project_name": target.name,
        },
        "items": [{"id": str(page.id), "name": page.name, "access": page.access} for page in pages],
        "labels": label_changes,
        "dropped": dropped,
        "removed_people": [],
        "warnings": warnings,
    }
    return Plan(
        summary=summary,
        data={
            "source": source,
            "target": target,
            "pages": pages,
            "left_behind": left_behind,
            "labels": label_data,
            "user": user,
        },
    )


def move_page(user, slug, project_id, page_id, target_workspace_slug, target_project_id, fingerprint):
    with transaction.atomic():
        plan = plan_page_move(user, slug, project_id, page_id, target_workspace_slug, target_project_id, lock=True)
        if not fingerprint or fingerprint != plan.fingerprint:
            raise MoveError("plan_changed", "Something changed since the preview. Review the move again.", 409)
        return _apply(plan)


def _apply(plan):
    source, target = plan.data["source"], plan.data["target"]
    pages, left_behind = plan.data["pages"], plan.data["left_behind"]
    root = pages[0]
    ids = [page.id for page in pages]
    where = {"project_id": target.id, "workspace_id": target.workspace_id}

    ProjectPage.objects.filter(page_id__in=ids, project_id=source.id).update(**where)
    if root.parent_id:
        Page.all_objects.filter(pk=root.id).update(parent=None)
    if left_behind:
        Page.all_objects.filter(pk__in=[page.id for page in left_behind]).update(parent=None)

    for row_id, label_id in plan.data["labels"].items():
        if label_id is None:
            PageLabel.all_objects.filter(pk=row_id).delete()
        else:
            PageLabel.all_objects.filter(pk=row_id).update(label_id=label_id)

    for model, lookup in FOLLOWING_ROWS:
        model.all_objects.filter(**{f"{lookup}__in": ids}).update(**where)
    if source.workspace_id != target.workspace_id:
        for model, lookup in WORKSPACE_ROWS:
            model.all_objects.filter(**{f"{lookup}__in": ids}).update(workspace_id=target.workspace_id)
    # Removed links to the source project would point across workspaces if ever restored.
    ProjectPage.all_objects.filter(page_id__in=ids, deleted_at__isnull=False).delete()

    MovedEntity.objects.bulk_create(
        [
            MovedEntity(
                entity_type=MovedEntity.EntityType.PAGE,
                entity_id=page.id,
                from_workspace_id=source.workspace_id,
                from_project_id=source.id,
                created_by=plan.data["user"],
            )
            for page in pages
        ]
    )

    DeployBoard.all_objects.filter(entity_name="page", entity_identifier__in=ids).delete()
    UserFavorite.all_objects.filter(entity_type="page", entity_identifier__in=ids).delete()
    UserRecentVisit.all_objects.filter(entity_name="page", entity_identifier__in=ids).delete()

    return {
        "id": str(root.id),
        "workspace_slug": target.workspace.slug,
        "project_id": str(target.id),
        "moved": [str(page_id) for page_id in ids],
    }
