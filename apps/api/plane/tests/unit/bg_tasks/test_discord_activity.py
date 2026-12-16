# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discord events from the activity feed: one `issue_activity` call (one save) gives one
message, whatever number of fields it changed."""

import json
from unittest import mock

import pytest

from plane.bgtasks.discord import message as m
from plane.bgtasks.discord_task import issue_activity_events
from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import Issue, IssueActivity, IssueComment, Label, Project, ProjectMember, State

pytestmark = pytest.mark.unit


@pytest.fixture
def world(db, workspace, create_user):
    project = Project.objects.create(name="Supa", identifier="SUPA", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=workspace)
    doing = State.objects.create(name="Doing", group="started", project=project, workspace=workspace)
    issue = Issue.objects.create(name="Bug", project=project, workspace=workspace, state=todo, priority="low")
    other = Issue.objects.create(name="Other", project=project, workspace=workspace, state=todo)
    bug = Label.objects.create(name="bug", project=project, workspace=workspace)
    return {
        "workspace": workspace,
        "project": project,
        "issue": issue,
        "other": other,
        "todo": todo,
        "doing": doing,
        "bug": bug,
        "user": create_user,
    }


def _run(world, type, requested, current=None, issue=None):
    issue_activity(
        type=type,
        requested_data=json.dumps(requested) if requested is not None else None,
        current_instance=json.dumps(current) if current is not None else None,
        issue_id=str((issue or world["issue"]).id),
        actor_id=str(world["user"].id),
        project_id=str(world["project"].id),
        epoch=1,
        notification=False,
    )


@pytest.fixture
def dispatched():
    with (
        mock.patch("plane.bgtasks.discord_task.dispatch_event") as dispatch,
        mock.patch("plane.bgtasks.discord_task.debounce_event") as debounce,
    ):
        yield dispatch, debounce


class TestOneSaveOneMessage:
    def test_several_fields_in_one_save_are_one_message(self, world, dispatched):
        dispatch, debounce = dispatched
        current = {
            "name": "Bug",
            "priority": "low",
            "state_id": str(world["todo"].id),
            "label_ids": [],
            "target_date": None,
            "sort_order": 1,
        }
        requested = {
            "name": "Login fails",
            "priority": "urgent",
            "state_id": str(world["doing"].id),
            "label_ids": [str(world["bug"].id)],
            "target_date": "2026-12-31",
            "sort_order": 2,
        }
        _run(world, "issue.activity.updated", requested, current)

        assert dispatch.call_count == 1
        kind, event_id, activity = dispatch.call_args.args[:3]
        assert (kind, event_id) == (m.WORK_ITEM_ACTIVITY, str(world["issue"].id))
        assert activity["actor_id"] == str(world["user"].id)
        by_field = {c["field"]: c for c in activity["changes"]}
        assert set(by_field) == {"name", "priority", "state", "labels", "target_date"}  # sort order is noise
        assert (by_field["name"]["old"], by_field["name"]["new"]) == ("Bug", "Login fails")
        assert by_field["state"]["kind"] == m.STATUS_CHANGED
        assert by_field["state"]["new_id"] == str(world["doing"].id)
        assert by_field["priority"]["kind"] == m.WORK_ITEM_UPDATED
        debounce.assert_not_called()  # no description in this save
        json.dumps(activity)  # travels as Celery arguments

    def test_noise_only_sends_nothing(self, world, dispatched):
        dispatch, debounce = dispatched
        _run(world, "issue.activity.updated", {"sort_order": 2}, {"sort_order": 1})
        dispatch.assert_not_called()
        debounce.assert_not_called()

    def test_creation(self, world, dispatched):
        dispatch, _ = dispatched
        _run(world, "issue.activity.created", {})
        assert [c.args[:2] for c in dispatch.call_args_list] == [(m.WORK_ITEM_CREATED, str(world["issue"].id))]

    def test_relation_is_announced_on_the_side_the_user_acted_on(self, world, dispatched):
        dispatch, _ = dispatched
        _run(
            world,
            "issue_relation.activity.created",
            {"issues": [str(world["other"].id)], "relation_type": "blocked_by"},
        )
        # Plane records the relation on both work items; Discord gets one message.
        assert IssueActivity.objects.filter(field__in=["blocked_by", "blocking"]).count() == 2
        assert dispatch.call_count == 1
        changes = dispatch.call_args.args[2]["changes"]
        assert [(c["field"], c["kind"], c["issue_id"]) for c in changes] == [
            ("blocked_by", m.RELATION_CHANGED, str(world["issue"].id))
        ]

    def test_comment_events(self, world, dispatched):
        dispatch, _ = dispatched
        comment = IssueComment.objects.create(
            issue=world["issue"], project=world["project"], workspace=world["workspace"], comment_html="<p>a</p>"
        )
        _run(world, "comment.activity.created", {"id": str(comment.id), "comment_html": "<p>a</p>"})
        _run(
            world,
            "comment.activity.updated",
            {"comment_html": "<p>b</p>"},
            {"id": str(comment.id), "comment_html": "<p>a</p>"},
        )
        _run(world, "comment.activity.deleted", {"comment_id": str(comment.id)})
        assert [(c.args[0], c.args[1], c.args[2].get("verb")) for c in dispatch.call_args_list] == [
            (m.COMMENT_CREATED, str(comment.id), "created"),
            (m.COMMENT_UPDATED, str(comment.id), "updated"),
            (m.COMMENT_UPDATED, str(comment.id), "deleted"),
        ]

    def test_deletion(self, world, dispatched):
        dispatch, _ = dispatched
        _run(world, "issue.activity.deleted", {"issue_id": str(world["issue"].id)}, {})
        assert dispatch.call_args.args[:3] == (
            m.WORK_ITEM_DELETED,
            str(world["issue"].id),
            {"actor_id": str(world["user"].id), "verb": "deleted"},
        )

    def test_a_failing_dispatch_never_breaks_the_activity_feed(self, world):
        with mock.patch("plane.bgtasks.discord_task.dispatch_event", side_effect=RuntimeError("down")):
            _run(world, "issue.activity.updated", {"priority": "high"}, {"priority": "low"})
        assert IssueActivity.objects.filter(field="priority").count() == 1


class TestAttachmentEvents:
    def test_added_and_removed(self):
        asset_id = "0b1f4c8e-6a1f-4f5e-9c39-2f1b0b6c2b11"
        issue_id = "7d0f1a8e-6a1f-4f5e-9c39-2f1b0b6c2b11"
        added = issue_activity_events(
            "attachment.activity.created", [], None, json.dumps({"id": asset_id}), issue_id, None
        )
        removed = issue_activity_events(
            "attachment.activity.deleted", [], None, json.dumps({"id": asset_id}), issue_id, None
        )
        unknown = issue_activity_events("attachment.activity.deleted", [], None, None, issue_id, None)
        assert [(e[0], e[1]) for e in added + removed + unknown] == [
            (m.ATTACHMENT_CREATED, asset_id),
            (m.ATTACHMENT_DELETED, asset_id),
            (m.ATTACHMENT_DELETED, issue_id),  # older callers: the work item is still named
        ]

    def test_reactions_and_votes_are_not_announced(self):
        for kind in (
            "issue_reaction.activity.created",
            "comment_reaction.activity.created",
            "issue_vote.activity.created",
        ):
            assert issue_activity_events(kind, [], "{}", None, None, None) == []


class TestPlanningChanges:
    def test_start_date_cycle_and_module(self, world, dispatched):
        from django.core import serializers as django_serializers

        from plane.db.models import Cycle, CycleIssue, Module

        dispatch, _ = dispatched
        _run(world, "issue.activity.updated", {"start_date": "2026-12-01"}, {"start_date": None})
        cycle = Cycle.objects.create(
            name="Sprint 4", project=world["project"], workspace=world["workspace"], owned_by=world["user"]
        )
        link = CycleIssue.objects.create(
            cycle=cycle, issue=world["issue"], project=world["project"], workspace=world["workspace"]
        )
        _run(
            world,
            "cycle.activity.created",
            {"cycle_id": str(cycle.id), "issues": [str(world["issue"].id)]},
            {"updated_cycle_issues": [], "created_cycle_issues": django_serializers.serialize("json", [link])},
        )
        module = Module.objects.create(name="Auth", project=world["project"], workspace=world["workspace"])
        _run(world, "module.activity.created", {"module_id": str(module.id)})
        _run(world, "module.activity.deleted", {"module_id": str(module.id)}, {"module_name": "Auth"})

        fields = [
            [(c["field"], c["old"], c["new"]) for c in call.args[2]["changes"]] for call in dispatch.call_args_list
        ]
        assert fields == [
            [("start_date", "", "2026-12-01")],
            [("cycles", "", "Sprint 4")],
            [("modules", "", "Auth")],
            [("modules", "Auth", "")],
        ]
        assert {c.args[0] for c in dispatch.call_args_list} == {m.WORK_ITEM_ACTIVITY}


@pytest.mark.contract
class TestBulkDelete:
    @mock.patch("plane.bgtasks.discord_task.discord_work_items_deleted_task.delay")
    def test_bulk_delete_announces_each_work_item(self, delay, world, django_capture_on_commit_callbacks):
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(user=world["user"])
        url = f"/api/workspaces/{world['workspace'].slug}/projects/{world['project'].id}/bulk-delete-issues/"
        ids = [str(world["issue"].id), str(world["other"].id)]
        with django_capture_on_commit_callbacks(execute=True):
            assert client.delete(url, {"issue_ids": ids}, format="json").status_code == 200
        issue_ids, actor_id, slug = delay.call_args.args[:3]
        assert (sorted(issue_ids), actor_id, slug) == (sorted(ids), str(world["user"].id), world["workspace"].slug)

    @mock.patch("plane.bgtasks.discord_task.dispatch_event")
    def test_task_sends_one_deleted_event_per_item(self, dispatch, world):
        from plane.bgtasks.discord_task import discord_work_items_deleted_task

        discord_work_items_deleted_task([str(world["issue"].id), str(world["other"].id)], str(world["user"].id), "ws")
        assert [c.args[:2] for c in dispatch.call_args_list] == [
            (m.WORK_ITEM_DELETED, str(world["issue"].id)),
            (m.WORK_ITEM_DELETED, str(world["other"].id)),
        ]
        assert dispatch.call_args.args[2] == {"actor_id": str(world["user"].id), "verb": "deleted"}
