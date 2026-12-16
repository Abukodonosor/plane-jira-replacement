# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Rules shared by the work item and page moves.

Both moves are planned first (read only) and applied second. The plan is what the
preview shows and what the move does: the move re-plans under row locks and refuses
when the fingerprint of the new plan differs from the one the user confirmed.
"""

# Python imports
import hashlib
import json
from dataclasses import dataclass, field

# Django imports
from django.core.exceptions import ValidationError
from django.db.models import Q

# Module imports
from plane.app.permissions import ROLE
from plane.db.models import Label, Project, ProjectMember, State, StateGroup, WorkspaceMember

# A move touches every row of every item in the tree; bound it so one request cannot
# lock a whole project.
MAX_MOVE_ITEMS = 500


class MoveError(Exception):
    """A move that must not happen. ``status`` is the HTTP status the API answers with.

    Every denial for something the caller cannot see uses 404, the same answer as for
    something that does not exist, so a denied move does not reveal what is there.
    """

    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class Target:
    project: Project
    role: int


@dataclass
class Plan:
    """What a move will do. ``summary`` is the preview the user confirms."""

    summary: dict
    # Opaque data apply() needs; never shown.
    data: dict = field(default_factory=dict)

    @property
    def fingerprint(self):
        return fingerprint(self.summary)


def fingerprint(summary):
    """Stable hash of everything the user agreed to.

    Keys the target will hand out (``new_key``) are left out: another item created in the
    target between preview and move shifts them without changing what is kept or dropped.
    """

    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k != "new_key"}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    payload = json.dumps(strip(summary), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def project_role(user_id, project_id):
    """The user's role in an active project membership, or None."""
    return (
        ProjectMember.objects.filter(member_id=user_id, project_id=project_id, is_active=True)
        .values_list("role", flat=True)
        .first()
    )


def source_role(user, slug, project_id):
    """The user's role in the source project, or None.

    Like the target, the source needs an active workspace membership as well as an
    active project membership: a project membership left behind after someone was
    removed from the workspace must not be enough to move things out of it.
    """
    if not WorkspaceMember.objects.filter(member=user, workspace__slug=slug, is_active=True).exists():
        return None
    return (
        ProjectMember.objects.filter(
            member=user, project_id=project_id, workspace__slug=slug, is_active=True
        )
        .values_list("role", flat=True)
        .first()
    )


def resolve_target(user, source_project, target_workspace_slug, target_project_id):
    """The project to move into, if the user may create items there.

    The target comes from the request body, so it is checked like any other untrusted
    reference: the user must be an active member of its workspace and an ADMIN or MEMBER
    of the project. Anything else is a 404, whether the project exists or not.
    """
    not_found = MoveError("target_not_found", "Target project not found.", status=404)
    if not target_workspace_slug or not target_project_id:
        raise MoveError("target_required", "Choose a workspace and a project to move to.")

    try:
        project = Project.objects.select_related("workspace").get(
            pk=target_project_id, workspace__slug=target_workspace_slug, archived_at__isnull=True
        )
    except (Project.DoesNotExist, ValidationError, ValueError, TypeError):
        # A malformed id is just another unknown project.
        raise not_found

    if not WorkspaceMember.objects.filter(member=user, workspace_id=project.workspace_id, is_active=True).exists():
        raise not_found
    role = project_role(user.id, project.id)
    if role is None:
        raise not_found
    if role < ROLE.MEMBER.value:
        raise MoveError("target_forbidden", "You can't add items to the target project.", status=403)
    if project.id == source_project.id:
        raise MoveError("same_project", "The item is already in this project.")
    return Target(project=project, role=role)


def check_same_workspace(source_project, target_project, code, message):
    if source_project.workspace_id != target_project.workspace_id:
        raise MoveError(code, message)


class StateMapper:
    """Maps a source state to the target project's state with the same name, else the
    first state of the same group, else the target's default state."""

    def __init__(self, target_project):
        states = list(
            State.objects.filter(project_id=target_project.id)
            .exclude(group=StateGroup.TRIAGE.value)
            .order_by("sequence", "created_at")
        )
        self.by_name = {}
        self.by_group = {}
        for state in states:
            self.by_name.setdefault(state.name.strip().lower(), state)
            self.by_group.setdefault(state.group, state)
        self.default = next((s for s in states if s.default), states[0] if states else None)

    def map(self, state):
        """Return (target state or None, how it was matched)."""
        if state is not None:
            match = self.by_name.get(state.name.strip().lower())
            if match is not None:
                return match, "name"
            match = self.by_group.get(state.group)
            if match is not None:
                return match, "group"
        return self.default, "default"


class LabelMapper:
    """Maps a label to the target project's label with the same name (case-insensitive).

    Labels without a project belong to the whole workspace and stay valid as long as the
    item stays in that workspace. Missing labels are dropped, not created: creating them
    would quietly add labels to someone else's project.
    """

    def __init__(self, target_project):
        self.workspace_id = target_project.workspace_id
        labels = Label.objects.filter(
            Q(project_id=target_project.id) | Q(project__isnull=True, workspace_id=target_project.workspace_id)
        ).order_by("created_at")
        self.by_name = {}
        for label in labels:
            # Project labels win over workspace labels of the same name.
            key = label.name.strip().lower()
            if key not in self.by_name or label.project_id is not None:
                self.by_name[key] = label

    def map(self, label):
        if label.project_id is None and label.workspace_id == self.workspace_id:
            return label
        return self.by_name.get(label.name.strip().lower())


def assignable_user_ids(project_id, user_ids):
    """Users who may be assigned in the project: active ADMIN or MEMBER, the rule the
    work item serializer applies."""
    return set(
        ProjectMember.objects.filter(
            project_id=project_id, member_id__in=user_ids, is_active=True, role__gte=ROLE.MEMBER.value
        ).values_list("member_id", flat=True)
    )


def users_who_can_view_issue(project, user_ids, created_by_id):
    """Of ``user_ids``, those who could open a work item created by ``created_by_id`` in
    ``project``: members above GUEST, guests when the project shares everything with
    them, and a restricted guest only for their own items (``visible_issue_q``)."""
    allowed = set()
    rows = ProjectMember.objects.filter(project_id=project.id, member_id__in=user_ids, is_active=True).values_list(
        "member_id", "role"
    )
    for member_id, role in rows:
        if role > ROLE.GUEST.value or project.guest_view_all_features or member_id == created_by_id:
            allowed.add(member_id)
    return allowed


def display_name(user):
    return user.display_name or user.first_name or "Unknown user"
