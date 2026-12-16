# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Move a work item, with its sub-items, to another project.

The move updates rows in place: the work item keeps its id, so comments, reactions,
attachments, activity and versions follow by changing their project (and workspace).
The item gets the next key of the target project; the old key stays reserved in the
source and resolves to the new place through ``MovedEntity``.
"""

# Python imports
import time

# Django imports
from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone

# Module imports
from plane.app.permissions import ROLE
from plane.db.models import (
    CommentReaction,
    CycleIssue,
    Description,
    DescriptionVersion,
    EstimatePoint,
    FileAsset,
    IntakeIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueBlocker,
    IssueComment,
    IssueDescriptionVersion,
    IssueLabel,
    IssueLink,
    IssueMention,
    IssueReaction,
    IssueRelation,
    IssueSequence,
    IssueSubscriber,
    IssueVersion,
    IssueVote,
    ModuleIssue,
    MovedEntity,
    Project,
    ProjectIssueType,
    StateGroup,
    UserFavorite,
    UserRecentVisit,
)
from plane.db.models.intake import IntakeIssueStatus
from plane.db.models.integration.github import GithubIssueSync
from plane.db.models.issue import IssueAttachment
from plane.utils.epic import get_or_create_epic_type
from plane.utils.uuid import convert_uuid_to_integer

from .common import (
    MAX_MOVE_ITEMS,
    LabelMapper,
    MoveError,
    Plan,
    StateMapper,
    assignable_user_ids,
    check_same_workspace,
    display_name,
    source_role,
    resolve_target,
    users_who_can_view_issue,
)

# Rows that belong to a moved work item and simply follow it: their project and
# workspace are rewritten. (model, lookup from the row to the moved issue id)
FOLLOWING_ROWS = [
    (IssueAssignee, "issue_id"),
    (IssueLabel, "issue_id"),
    (IssueSubscriber, "issue_id"),
    (IssueMention, "issue_id"),
    (IssueReaction, "issue_id"),
    (IssueVote, "issue_id"),
    (IssueLink, "issue_id"),
    (IssueAttachment, "issue_id"),
    (IssueActivity, "issue_id"),
    (IssueComment, "issue_id"),
    (CommentReaction, "comment__issue_id"),
    (IssueVersion, "issue_id"),
    (IssueDescriptionVersion, "issue_id"),
    # A relation row is stored on the side of its `issue`; the other side's rows stay put.
    (IssueRelation, "issue_id"),
    (IssueBlocker, "block_id"),
    (FileAsset, "issue_id"),
    (FileAsset, "comment__issue_id"),
]

# Links to things that live in the source project and cannot follow: dropped (and
# listed in the preview).
DROPPED_ROWS = [
    (CycleIssue, "issue_id"),
    (ModuleIssue, "issue_id"),
    (IntakeIssue, "issue_id"),
    # A GitHub sync belongs to the repository sync set up for the source project.
    (GithubIssueSync, "issue_id"),
]

# Every relation that points at Issue, and how the move treats it. The completeness
# test fails when a model gains a reference to Issue that is not listed here, so a new
# table can't silently keep a moved item in its old project.
ISSUE_REFERENCES = {
    # follows the item (FOLLOWING_ROWS)
    "db.IssueAssignee.issue": "follows",
    "db.IssueLabel.issue": "follows",
    "db.IssueSubscriber.issue": "follows",
    "db.IssueMention.issue": "follows",
    "db.IssueReaction.issue": "follows",
    "db.IssueVote.issue": "follows",
    "db.IssueLink.issue": "follows",
    "db.IssueAttachment.issue": "follows",
    "db.IssueActivity.issue": "follows",
    "db.IssueComment.issue": "follows",
    "db.IssueVersion.issue": "follows",
    "db.IssueDescriptionVersion.issue": "follows",
    "db.IssueRelation.issue": "follows",
    "db.IssueBlocker.block": "follows",
    "db.FileAsset.issue": "follows",
    # dropped (DROPPED_ROWS)
    "db.CycleIssue.issue": "dropped",
    "db.ModuleIssue.issue": "dropped",
    "db.IntakeIssue.issue": "dropped",
    "db.GithubIssueSync.issue": "dropped",
    # handled explicitly
    "db.Issue.parent": "tree: sub-items move along, a parent outside the tree is dropped",
    "db.IssueSequence.issue": "old number reserved, new number issued in the target",
    "db.IssueRelation.related_issue": "the other item's row; keeps its project",
    "db.IssueBlocker.blocked_by": "the other item's row; keeps its project",
    "db.InitiativeEpic.epic": "initiatives are workspace-wide; kept within the workspace",
    "db.DraftIssue.parent": "someone's draft pointing at the item; the reference stays valid",
    "db.IntakeIssue.duplicate_to": "another intake item pointing at the item; stays valid",
}

COMMENT_REFERENCES = {
    "db.CommentReaction.comment": "follows",
    "db.FileAsset.comment": "follows",
    "db.IssueActivity.issue_comment": "follows (via issue)",
    "db.IssueComment.parent": "replies are comments of the same item",
    "db.GithubCommentSync.comment": "dropped with the item's GitHub sync (cascade from GithubIssueSync)",
}


def _key(identifier, sequence_id):
    return f"{identifier}-{sequence_id}"


def _load_source(user, slug, project_id, issue_id, lock=False):
    """The work item to move, if the user may move it.

    Work items are moved by ADMINs and MEMBERs of their project, the people who may edit
    them. GUESTs never move items, even where they created them. Callers that are not
    project members get a 404.
    """
    role = source_role(user, slug, project_id)
    queryset = Issue.objects.filter(pk=issue_id, project_id=project_id, workspace__slug=slug)
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    issue = queryset.first()
    if issue is None or role is None:
        raise MoveError("not_found", "Work item not found.", status=404)
    if role < ROLE.MEMBER.value:
        raise MoveError("source_forbidden", "Only project admins and members can move work items.", status=403)
    if issue.is_draft:
        raise MoveError("draft", "Drafts can't be moved.")
    if issue.archived_at is not None:
        raise MoveError("archived", "Restore the work item before moving it.")
    return issue


def _collect_tree(root):
    """The root and its sub-items in the same project, breadth first."""
    issues = [root]
    frontier = [root.id]
    seen = {root.id}
    while frontier:
        children = list(
            Issue.objects.filter(parent_id__in=frontier, project_id=root.project_id)
            .exclude(pk__in=seen)
            .select_related("state", "type")
            .order_by("sequence_id")
        )
        frontier = []
        for child in children:
            seen.add(child.id)
            issues.append(child)
            frontier.append(child.id)
        if len(issues) > MAX_MOVE_ITEMS:
            raise MoveError("too_many", f"A move is limited to {MAX_MOVE_ITEMS} work items including sub-items.")
    return issues


def plan_issue_move(user, slug, project_id, issue_id, target_workspace_slug, target_project_id, lock=False):
    """Work out what moving the work item would do, without changing anything."""
    root = _load_source(user, slug, project_id, issue_id, lock=lock)
    source = Project.objects.select_related("workspace").get(pk=project_id)
    target = resolve_target(user, source, target_workspace_slug, target_project_id).project
    # Work items never leave their workspace: types, initiatives, relations and views are
    # workspace-wide, and only pages are meant to cross (see docs/prototypes).
    check_same_workspace(
        source, target, "work_item_other_workspace", "Work items can only be moved within their workspace."
    )

    issues = _collect_tree(root)
    ids = [issue.id for issue in issues]
    if lock:
        # Lock the whole tree, in a stable order, so two moves can't interleave.
        list(Issue.objects.select_for_update().filter(pk__in=ids).order_by("id").values_list("id", flat=True))
        issues = _collect_tree(root)
        ids = [issue.id for issue in issues]

    # Items still waiting in intake are decided there first.
    if (
        IntakeIssue.objects.filter(
            issue_id__in=ids, status__in=[IntakeIssueStatus.PENDING, IntakeIssueStatus.SNOOZED]
        ).exists()
        or Issue.objects.filter(pk__in=ids, state__group=StateGroup.TRIAGE.value).exists()
    ):
        raise MoveError("in_intake", "Accept or decline the work item in intake before moving it.")

    states = StateMapper(target)
    if states.default is None:
        raise MoveError("target_has_no_states", "The target project has no states.")
    labels = LabelMapper(target)
    by_id = {issue.id: issue for issue in issues}
    keys = {issue.id: _key(source.identifier, issue.sequence_id) for issue in issues}

    next_sequence = (IssueSequence.objects.filter(project_id=target.id).aggregate(m=Max("sequence"))["m"] or 0) + 1
    items, data_items = [], {}
    dropped, removed_people, label_changes = [], [], []

    target_estimate_points = {}
    if target.estimate_id:
        for point in EstimatePoint.objects.filter(estimate_id=target.estimate_id):
            target_estimate_points.setdefault(point.value.strip().lower(), point)
    enabled_type_ids = set(
        ProjectIssueType.objects.filter(project_id=target.id).values_list("issue_type_id", flat=True)
    )

    for offset, issue in enumerate(issues):
        key = keys[issue.id]
        state, matched_by = states.map(issue.state)
        item = {
            "id": str(issue.id),
            "name": issue.name,
            "old_key": key,
            "new_key": _key(target.identifier, next_sequence + offset),
            "state": {"from": issue.state.name if issue.state else None, "to": state.name, "matched_by": matched_by},
        }
        data = {"state_id": state.id, "state_group": state.group, "parent_id": issue.parent_id, "type": "keep"}

        if issue.parent_id and issue.parent_id not in by_id:
            parent = Issue.all_objects.filter(pk=issue.parent_id).select_related("project").first()
            dropped.append(
                {
                    "item": key,
                    "type": "parent",
                    "name": _key(parent.project.identifier, parent.sequence_id) if parent else "",
                }
            )
            data["parent_id"] = None

        if issue.estimate_point_id:
            point = EstimatePoint.all_objects.filter(pk=issue.estimate_point_id).first()
            match = target_estimate_points.get(point.value.strip().lower()) if point else None
            data["estimate_point_id"] = match.id if match else None
            if match is None:
                dropped.append({"item": key, "type": "estimate", "name": point.value if point else ""})

        if issue.type_id:
            if issue.type.is_epic:
                data["type"] = "epic"
            elif issue.type_id not in enabled_type_ids:
                data["type"] = None
                dropped.append({"item": key, "type": "work_item_type", "name": issue.type.name})

        items.append(item)
        data_items[str(issue.id)] = data

    for row in IssueLabel.objects.filter(issue_id__in=ids).select_related("label").order_by("created_at"):
        mapped = labels.map(row.label)
        label_changes.append(
            {"item": keys[row.issue_id], "from": row.label.name, "to": mapped.name if mapped else None}
        )
        data_items[str(row.issue_id)].setdefault("labels", {})[str(row.id)] = str(mapped.id) if mapped else None

    for row in CycleIssue.objects.filter(issue_id__in=ids).select_related("cycle"):
        dropped.append({"item": keys[row.issue_id], "type": "cycle", "name": row.cycle.name})
    for row in ModuleIssue.objects.filter(issue_id__in=ids).select_related("module"):
        dropped.append({"item": keys[row.issue_id], "type": "module", "name": row.module.name})
    for row in IntakeIssue.objects.filter(issue_id__in=ids):
        dropped.append({"item": keys[row.issue_id], "type": "intake", "name": ""})
    for row in GithubIssueSync.objects.filter(issue_id__in=ids):
        dropped.append({"item": keys[row.issue_id], "type": "github_sync", "name": row.issue_url})

    assignees = list(IssueAssignee.objects.filter(issue_id__in=ids).select_related("assignee"))
    keep_assignees = assignable_user_ids(target.id, {row.assignee_id for row in assignees})
    for row in assignees:
        if row.assignee_id not in keep_assignees:
            removed_people.append({"item": keys[row.issue_id], "type": "assignee", "name": display_name(row.assignee)})
            data_items[str(row.issue_id)].setdefault("remove_assignees", []).append(str(row.assignee_id))

    for row in IssueSubscriber.objects.filter(issue_id__in=ids).select_related("subscriber"):
        allowed = users_who_can_view_issue(target, {row.subscriber_id}, by_id[row.issue_id].created_by_id)
        if row.subscriber_id not in allowed:
            removed_people.append(
                {"item": keys[row.issue_id], "type": "subscriber", "name": display_name(row.subscriber)}
            )
            data_items[str(row.issue_id)].setdefault("remove_subscribers", []).append(str(row.subscriber_id))

    summary = {
        "kind": "issue",
        "source": {
            "workspace_slug": source.workspace.slug,
            "project_id": str(source.id),
            "project_identifier": source.identifier,
        },
        "target": {
            "workspace_slug": target.workspace.slug,
            "workspace_name": target.workspace.name,
            "project_id": str(target.id),
            "project_identifier": target.identifier,
            "project_name": target.name,
        },
        "items": items,
        "labels": label_changes,
        "dropped": sorted(dropped, key=lambda d: (d["item"], d["type"], d["name"])),
        "removed_people": sorted(removed_people, key=lambda d: (d["item"], d["type"], d["name"])),
    }
    return Plan(
        summary=summary,
        data={"source": source, "target": target, "issues": issues, "items": data_items, "keys": keys},
    )


def move_issue(user, slug, project_id, issue_id, target_workspace_slug, target_project_id, fingerprint):
    """Move the work item and its sub-items in one transaction.

    ``fingerprint`` is the one the preview returned; if the plan changed since, nothing
    is moved and a 409 tells the client to preview again.
    """
    with transaction.atomic():
        plan = plan_issue_move(user, slug, project_id, issue_id, target_workspace_slug, target_project_id, lock=True)
        if not fingerprint or fingerprint != plan.fingerprint:
            raise MoveError("plan_changed", "Something changed since the preview. Review the move again.", 409)
        return _apply(user, plan)


def _apply(user, plan):
    source, target = plan.data["source"], plan.data["target"]
    issues, items, keys = plan.data["issues"], plan.data["items"], plan.data["keys"]
    ids = [issue.id for issue in issues]
    where = {"project_id": target.id, "workspace_id": target.workspace_id}

    # Same lock Issue.save takes before numbering a new item in the project.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [convert_uuid_to_integer(target.id)])
    last = IssueSequence.all_objects.filter(project_id=target.id).aggregate(m=Max("sequence"))["m"] or 0

    epic_type = None
    new_keys = {}
    for offset, issue in enumerate(issues):
        data = items[str(issue.id)]
        sequence = last + 1 + offset
        new_keys[issue.id] = _key(target.identifier, sequence)

        # The old number stays reserved in the source so the old key keeps meaning this item.
        IssueSequence.all_objects.filter(issue_id=issue.id, project_id=source.id).update(issue=None)
        IssueSequence.objects.create(
            issue_id=issue.id, sequence=sequence, project=target, workspace_id=target.workspace_id
        )
        MovedEntity.objects.create(
            entity_type=MovedEntity.EntityType.ISSUE,
            entity_id=issue.id,
            from_workspace_id=source.workspace_id,
            from_project_id=source.id,
            from_sequence_id=issue.sequence_id,
        )

        changes = {
            **where,
            "sequence_id": sequence,
            "state_id": data["state_id"],
            "parent_id": data["parent_id"],
            # Issue.save keeps completed_at in step with the state group; update() bypasses it.
            "completed_at": (
                (issue.completed_at or timezone.now()) if data["state_group"] == StateGroup.COMPLETED.value else None
            ),
        }
        if "estimate_point_id" in data:
            changes["estimate_point_id"] = data["estimate_point_id"]
        if data["type"] == "epic":
            epic_type = epic_type or get_or_create_epic_type(target)
            changes["type_id"] = epic_type.id
        elif data["type"] is None:
            changes["type_id"] = None
        Issue.all_objects.filter(pk=issue.id).update(**changes)

        if data.get("remove_assignees"):
            IssueAssignee.all_objects.filter(issue_id=issue.id, assignee_id__in=data["remove_assignees"]).delete()
        if data.get("remove_subscribers"):
            IssueSubscriber.all_objects.filter(issue_id=issue.id, subscriber_id__in=data["remove_subscribers"]).delete()
        for row_id, label_id in data.get("labels", {}).items():
            if label_id is None:
                IssueLabel.all_objects.filter(pk=row_id).delete()
            else:
                IssueLabel.all_objects.filter(pk=row_id).update(label_id=label_id)

    for model, lookup in DROPPED_ROWS:
        model.all_objects.filter(**{f"{lookup}__in": ids}).delete()
    for model, lookup in FOLLOWING_ROWS:
        model.all_objects.filter(**{f"{lookup}__in": ids}).update(**where)
    # Labels removed earlier (soft-deleted rows) still point at source labels; they are history only.
    IssueLabel.all_objects.filter(issue_id__in=ids, deleted_at__isnull=False).delete()

    # Comment bodies live in Description rows scoped like the comment.
    description_ids = IssueComment.all_objects.filter(issue_id__in=ids).values("description_id")
    Description.all_objects.filter(pk__in=description_ids).update(**where)
    DescriptionVersion.all_objects.filter(description_id__in=description_ids).update(**where)

    # Favorites and recent visits are per project: they would point at the old place.
    UserFavorite.all_objects.filter(entity_type="issue", entity_identifier__in=ids).delete()
    UserRecentVisit.all_objects.filter(entity_name="issue", entity_identifier__in=ids).delete()

    epoch = time.time()
    IssueActivity.objects.bulk_create(
        [
            IssueActivity(
                issue_id=issue.id,
                project_id=target.id,
                workspace_id=target.workspace_id,
                actor=user,
                created_by=user,
                verb="updated",
                field="project",
                old_value=keys[issue.id],
                new_value=new_keys[issue.id],
                comment=f"moved the work item from {keys[issue.id]} to {new_keys[issue.id]}",
                epoch=epoch,
            )
            for issue in issues
        ]
    )

    root = issues[0]
    return {
        "id": str(root.id),
        "workspace_slug": target.workspace.slug,
        "project_id": str(target.id),
        "project_identifier": target.identifier,
        "sequence_id": last + 1,
        "key": new_keys[root.id],
        "moved": [{"id": str(issue.id), "old_key": keys[issue.id], "new_key": new_keys[issue.id]} for issue in issues],
    }
