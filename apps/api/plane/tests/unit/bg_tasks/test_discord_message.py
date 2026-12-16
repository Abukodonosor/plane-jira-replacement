# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discord cards built from Plane events: layout, safety, images and limits."""

import html
import json
from uuid import uuid4

import pytest

from plane.bgtasks.discord import message as m
from plane.db.models import (
    FileAsset,
    Issue,
    IssueAssignee,
    IssueComment,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)

pytestmark = pytest.mark.unit

SITE = "https://plane.example.com"


@pytest.fixture
def world(db, workspace, create_user):
    workspace.name = "SUPA-low"
    workspace.save()
    create_user.display_name = "marko"
    create_user.save()
    ana = User.objects.create(email="ana@example.com", username="ana", display_name="ana")
    ivan = User.objects.create(email="ivan@example.com", username="ivan", display_name="ivan")
    WorkspaceMember.objects.create(workspace=workspace, member=ana, role=15)
    project = Project.objects.create(name="SUPA low", identifier="SUPA", workspace=workspace, created_by=create_user)
    for user in (create_user, ana):
        ProjectMember.objects.create(project=project, member=user, workspace=workspace, role=20)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=workspace)
    doing = State.objects.create(name="In Progress", group="started", project=project, workspace=workspace)
    issue = Issue.objects.create(
        name="Login page returns 500",
        project=project,
        workspace=workspace,
        state=doing,
        priority="high",
        created_by=create_user,
    )
    # AuditModel sets created_by from the request user on save; there is none in tests.
    Issue.objects.filter(pk=issue.pk).update(created_by=create_user)
    issue.refresh_from_db()
    IssueAssignee.objects.create(issue=issue, assignee=ana, project=project, workspace=workspace)
    return {
        "workspace": workspace,
        "project": project,
        "issue": issue,
        "todo": todo,
        "doing": doing,
        "marko": create_user,
        "ana": ana,
        "ivan": ivan,
    }


def _embed(message):
    return message.payload["embeds"][0]


def _rows(embed):
    return [line for line in embed["description"].split("\n") if line.startswith("**")]


def _image(workspace, project, *, comment=None, issue=None, mime="image/png", size=1000, entity=None):
    return FileAsset.objects.create(
        attributes={"name": "shot.png", "type": mime, "size": size},
        asset=f"{workspace.id}/{uuid4().hex}-shot.png",
        size=size,
        workspace=workspace,
        project=project,
        comment=comment,
        issue=issue,
        entity_type=entity or FileAsset.EntityTypeContext.COMMENT_DESCRIPTION,
        is_uploaded=True,
    )


def fake_loader(asset, max_bytes):
    return b"\x89PNG" + b"0" * 10


class TestCards:
    def test_new_work_item_card_has_rows_one_under_another(self, world):
        msg = m.build_message(m.WORK_ITEM_CREATED, world["issue"].id, {"actor_id": str(world["marko"].id)}, SITE)
        embed = _embed(msg)
        assert embed["author"]["name"] == "🆕 marko created a work item"
        assert embed["title"] == f"SUPA-{world['issue'].sequence_id} · Login page returns 500"
        assert embed["url"] == f"{SITE}/{world['workspace'].slug}/browse/SUPA-{world['issue'].sequence_id}/"
        assert _rows(embed) == [
            "**Space:** SUPA-low",
            "**Project:** SUPA low",
            "**Type:** Work item",
            "**Status:** 🟡 In Progress",
            "**Priority:** 🟠 High",
            "**Assignee:** ana",
            "**Reporter:** marko",
        ]
        assert msg.payload["allowed_mentions"] == {"parse": []}
        assert "fields" not in embed
        assert msg.files == []

    def test_status_change_shows_old_and_new(self, world):
        activity = {"actor_id": str(world["ana"].id), "old_value": str(world["todo"].id)}
        embed = _embed(m.build_message(m.STATUS_CHANGED, world["issue"].id, activity, SITE))
        assert embed["author"]["name"] == "🔄 ana changed the status"
        assert embed["description"].split("\n")[0] == "🔵 Todo → 🟡 In Progress"

    def test_assignee_change_lists_added_and_removed(self, world):
        activity = {
            "actor_id": str(world["marko"].id),
            "old_value": [str(world["ivan"].id)],
            "new_value": json.dumps([str(world["ana"].id)]),
        }
        embed = _embed(m.build_message(m.ASSIGNEE_CHANGED, world["issue"].id, activity, SITE))
        assert embed["author"]["name"] == "👥 marko changed the assignees"
        assert embed["description"].split("\n")[:2] == ["➕ ana", "➖ ivan"]

    def test_comment_card_quotes_the_comment_and_cannot_ping(self, world):
        text = "@everyone look <@123456789012345678> **now** [x](https://evil.example) & co"
        comment = IssueComment.objects.create(
            issue=world["issue"],
            project=world["project"],
            workspace=world["workspace"],
            actor=world["ana"],
            comment_html=f"<p>{html.escape(text)}</p>",
        )
        embed = _embed(m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE))
        assert embed["author"]["name"] == "💬 ana commented"
        first = embed["description"].split("\n")[0]
        assert first.startswith("> ")
        assert "@everyone" not in first and "<@1" not in first
        assert "\\*\\*now\\*\\*" in first and "\\[x\\]" in first
        # Entities from the stored HTML are decoded, not shown raw.
        assert "& co" in first and "&amp;" not in first and "&lt;" not in first

    def test_names_and_titles_are_escaped_and_truncated(self, world):
        world["issue"].name = "@here **bold** " + "x" * 230
        world["issue"].save()
        world["marko"].display_name = "@everyone"
        world["marko"].save()
        embed = _embed(m.build_message(m.WORK_ITEM_CREATED, world["issue"].id, {"actor_id": str(world["marko"].id)}))
        assert len(embed["title"]) <= 256
        assert "@everyone" not in embed["author"]["name"]
        assert "@everyone" not in embed["description"]

    def test_long_comment_is_truncated_within_discord_limits(self, world):
        comment = IssueComment.objects.create(
            issue=world["issue"],
            project=world["project"],
            workspace=world["workspace"],
            actor=world["ana"],
            comment_html="<p>" + "word " * 5000 + "</p>",
        )
        embed = _embed(m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE))
        assert len(embed["description"]) <= 4096
        assert "…" in embed["description"]

    def test_missing_objects_give_no_message(self, world):
        assert m.build_message(m.WORK_ITEM_CREATED, uuid4(), {}) is None
        assert m.build_message(m.COMMENT_CREATED, uuid4(), {}) is None
        assert m.build_message(m.ATTACHMENT_CREATED, "not-a-uuid", {}) is None

    def test_without_a_site_url_there_is_no_link(self, world, settings):
        settings.WEB_URL = None
        embed = _embed(m.build_message(m.WORK_ITEM_CREATED, world["issue"].id, {}, None))
        assert "url" not in embed


class TestImages:
    def _comment(self, world, html):
        return IssueComment.objects.create(
            issue=world["issue"],
            project=world["project"],
            workspace=world["workspace"],
            actor=world["ana"],
            comment_html="<p>see screenshot</p>" + html,
        )

    def test_comment_images_are_uploaded_as_files_never_linked(self, world):
        a = _image(world["workspace"], world["project"])
        comment = self._comment(world, f'<p>see</p><image-component src="{a.id}"></image-component>')
        msg = m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE, image_loader=fake_loader)
        assert [f.filename for f in msg.files] == ["image-1.png"]
        assert _embed(msg)["image"] == {"url": "attachment://image-1.png"}
        assert msg.payload["attachments"] == [{"id": 0, "filename": "image-1.png"}]
        dumped = json.dumps(msg.payload)
        assert str(a.id) not in dumped and "/api/assets/" not in dumped and a.asset.name not in dumped

    def test_images_of_another_project_are_ignored(self, world, create_user):
        other = Project.objects.create(
            name="Other", identifier="OTH", workspace=world["workspace"], created_by=create_user
        )
        foreign = _image(world["workspace"], other)
        comment = self._comment(world, f'<image-component src="{foreign.id}"></image-component>')
        msg = m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE, image_loader=fake_loader)
        assert msg.files == []

    def test_count_and_size_limits_with_a_note(self, world):
        small = [_image(world["workspace"], world["project"]) for _ in range(m.MAX_IMAGES + 1)]
        huge = _image(world["workspace"], world["project"], size=m.MAX_IMAGE_BYTES + 1)
        svg = _image(world["workspace"], world["project"], mime="image/svg+xml")
        html = "".join(f'<image-component src="{a.id}"></image-component>' for a in [*small, huge, svg])
        comment = self._comment(world, html)
        msg = m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE, image_loader=fake_loader)
        assert len(msg.files) == m.MAX_IMAGES
        assert "🖼️ 2 more images in Plane" in _embed(msg)["description"]

    def test_unreadable_image_is_skipped(self, world):
        a = _image(world["workspace"], world["project"])
        comment = self._comment(world, f'<image-component src="{a.id}"></image-component>')
        msg = m.build_message(m.COMMENT_CREATED, comment.id, {}, SITE, image_loader=lambda asset, n: None)
        assert msg.files == []
        assert "🖼️ 1 more image in Plane" in _embed(msg)["description"]

    def test_image_attachment_is_shown(self, world):
        a = _image(
            world["workspace"],
            world["project"],
            issue=world["issue"],
            entity=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        )
        msg = m.build_message(
            m.ATTACHMENT_CREATED, a.id, {"actor_id": str(world["ana"].id)}, SITE, image_loader=fake_loader
        )
        embed = _embed(msg)
        assert embed["author"]["name"] == "📎 ana attached a file"
        assert embed["image"] == {"url": "attachment://image-1.png"}
        assert embed["description"].startswith("📎 **shot.png** · 1000 B")

    def test_other_attachment_links_to_the_work_item_only(self, world):
        a = FileAsset.objects.create(
            attributes={"name": "report.pdf", "type": "application/pdf", "size": 2 * 1024 * 1024},
            asset=f"{world['workspace'].id}/{uuid4().hex}-report.pdf",
            size=2 * 1024 * 1024,
            workspace=world["workspace"],
            project=world["project"],
            issue=world["issue"],
            entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
            is_uploaded=True,
        )
        msg = m.build_message(m.ATTACHMENT_CREATED, a.id, {}, SITE, image_loader=fake_loader)
        embed = _embed(msg)
        assert msg.files == []
        assert "📎 **report.pdf** · 2.0 MB" in embed["description"]
        assert f"[Open in Plane]({embed['url']})" in embed["description"]
        assert "/api/assets/" not in json.dumps(msg.payload)


def _change(world, field, old="", new="", kind=None, verb="updated", issue=None, old_id=None, new_id=None):
    from plane.bgtasks.discord.changes import kind_of

    return {
        "kind": kind or kind_of(field),
        "issue_id": str((issue or world["issue"]).id),
        "field": field,
        "verb": verb,
        "old": old,
        "new": new,
        "old_id": old_id,
        "new_id": new_id,
    }


def _activity(world, *changes, actor="ana"):
    return {"actor_id": str(world[actor].id), "changes": list(changes)}


class TestNewWorkItemCard:
    def test_has_everything_a_new_item_is_announced_with(self, world):
        from plane.db.models import Cycle, CycleIssue, IssueLabel, IssueType, Label, Module, ModuleIssue

        issue, project, ws = world["issue"], world["project"], world["workspace"]
        parent = Issue.objects.create(name="Epic-ish", project=project, workspace=ws)
        epic = IssueType.objects.create(workspace=ws, name="Epic", is_epic=True)
        label = Label.objects.create(name="backend", project=project, workspace=ws)
        IssueLabel.objects.create(issue=issue, label=label, project=project, workspace=ws)
        cycle = Cycle.objects.create(name="Sprint 4", project=project, workspace=ws, owned_by=world["marko"])
        CycleIssue.objects.create(issue=issue, cycle=cycle, project=project, workspace=ws)
        module = Module.objects.create(name="Auth", project=project, workspace=ws)
        ModuleIssue.objects.create(issue=issue, module=module, project=project, workspace=ws)
        Issue.objects.filter(pk=issue.pk).update(
            parent=parent,
            type=epic,
            start_date="2026-12-01",
            target_date="2026-12-24",
            description_stripped="Steps: open /login &amp; submit @everyone",
        )

        msg = m.build_message(m.WORK_ITEM_CREATED, issue.id, {"actor_id": str(world["marko"].id)}, SITE)
        embed = _embed(msg)
        assert embed["author"]["name"] == "🆕 marko created an epic"
        lines = embed["description"].split("\n")
        assert lines[0].startswith("> Steps: open /login & submit") and "@everyone" not in lines[0]
        assert _rows(embed) == [
            "**Space:** SUPA-low",
            "**Project:** SUPA low",
            "**Type:** Epic",
            "**Status:** 🟡 In Progress",
            "**Priority:** 🟠 High",
            "**Assignee:** ana",
            "**Labels:** backend",
            "**Start date:** 2026-12-01",
            "**Due date:** 2026-12-24",
            f"**Parent:** [SUPA-{parent.sequence_id}]({SITE}/{ws.slug}/browse/SUPA-{parent.sequence_id}/)",
            "**Cycle:** Sprint 4",
            "**Modules:** Auth",
            "**Reporter:** marko",
        ]

    def test_type_is_shown_on_every_work_item_card(self, world):
        msg = m.build_message(
            m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, _change(world, "priority", "low", "high")), SITE
        )
        assert "**Type:** Work item" in _rows(_embed(msg))


class TestChangeCards:
    def test_several_fields_one_card_with_old_and_new(self, world):
        changes = [
            _change(world, "state", "Todo", "In Progress", old_id=str(world["todo"].id), new_id=str(world["doing"].id)),
            _change(world, "name", "Login 500", "Login page returns 500"),
            _change(world, "priority", "medium", "urgent"),
            _change(world, "assignees", "", "ana"),
            _change(world, "assignees", "ivan", ""),
            _change(world, "labels", "", "bug"),
            _change(world, "target_date", "", "2026-12-24"),
        ]
        msg = m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, *changes), SITE)
        embed = _embed(msg)
        assert embed["author"]["name"] == "✏️ ana updated the work item"
        assert embed["url"].endswith(f"/browse/SUPA-{world['issue'].sequence_id}/")
        top = embed["description"].split("\n\n")[0].split("\n")
        assert top == [
            "**Status:** 🔵 Todo → 🟡 In Progress",
            "**Assignees:** ➕ ana · ➖ ivan",
            "**Title:** Login 500 → Login page returns 500",
            "**Priority:** 🟡 Medium → 🔴 Urgent",
            "**Labels:** ➕ bug",
            "**Due date:** — → 2026-12-24",
        ]
        assert msg.payload["allowed_mentions"] == {"parse": []}

    @pytest.mark.parametrize(
        "change,headline",
        [
            (("state", "Todo", "Done"), "🔄 ana changed the status"),
            (("name", "a", "b"), "✏️ ana renamed the work item"),
            (("priority", "low", "high"), "🚩 ana changed the priority"),
            (("start_date", "", "2026-12-01"), "📅 ana changed the start date"),
            (("archived_at", "", "manual_archive"), "📦 ana archived the work item"),
            (("archived_at", "archive", "restore"), "♻️ ana restored the work item"),
            (("archived_at", "", "archive"), "📦 Plane archived the work item"),
            (("parent", "", "SUPA-1"), "🧩 ana made this a sub-item"),
            (("cycles", "", "Sprint 4"), "🔁 ana changed the cycle"),
        ],
    )
    def test_one_field_has_a_specific_headline(self, world, change, headline):
        msg = m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, _change(world, *change)), SITE)
        assert _embed(msg)["author"]["name"] == headline

    def test_relations_and_links_link_somewhere_safe(self, world):
        slug = world["workspace"].slug
        changes = [
            _change(world, "blocked_by", "", "SUPA-7", verb="updated"),
            _change(world, "relates_to", "SUPA-9", "", verb="deleted"),
            _change(world, "link", "", "https://example.com/spec_v2", verb="created"),
            _change(world, "link", "", "javascript:alert(1)", verb="created"),
        ]
        description = _embed(
            m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, *changes), SITE)
        )["description"]
        assert f"**Blocked by:** ➕ [SUPA-7]({SITE}/{slug}/browse/SUPA-7/)" in description
        assert f"**Relates to:** ➖ [SUPA-9]({SITE}/{slug}/browse/SUPA-9/)" in description
        assert "[example.com/spec\\_v2](https://example.com/spec_v2)" in description
        assert "](javascript:" not in description

    def test_text_in_changes_cannot_ping_or_format(self, world):
        change = _change(world, "name", "old", "@everyone <@123456789012345678> **x**")
        description = _embed(m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, change), SITE))[
            "description"
        ]
        assert "@everyone" not in description and "<@1" not in description and "\\*\\*x\\*\\*" in description

    def test_many_work_items_in_one_action_are_one_card(self, world):
        project, ws = world["project"], world["workspace"]
        issues = [Issue.objects.create(name=f"Item {i}", project=project, workspace=ws) for i in range(20)]
        changes = [_change(world, "cycles", "", "Sprint 4", verb="created", issue=i) for i in issues]
        embed = _embed(m.build_message(m.WORK_ITEM_ACTIVITY, issues[0].id, _activity(world, *changes), SITE))
        assert embed["author"]["name"] == "✏️ ana updated 20 work items"
        assert (
            f"[SUPA-{issues[0].sequence_id}]({SITE}/{ws.slug}/browse/SUPA-{issues[0].sequence_id}/)"
            in embed["description"]
        )
        assert f"…and {20 - m.MAX_LISTED} more" in embed["description"]
        assert len(embed["description"]) <= 4096

    def test_deleted_work_items_are_left_out(self, world):
        world["issue"].delete()
        activity = _activity(world, _change(world, "priority", "low", "high"))
        assert m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, activity, SITE) is None
        assert m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, {"changes": []}, SITE) is None

    def test_embed_stays_within_discord_limits(self, world):
        long = "x" * 5000
        changes = [_change(world, f, long, long) for f in ("name", "estimate")] + [
            _change(world, "labels", "", f"label {i} {long}") for i in range(40)
        ]
        embed = _embed(m.build_message(m.WORK_ITEM_ACTIVITY, world["issue"].id, _activity(world, *changes), SITE))
        assert len(embed["description"]) <= 4096 and len(embed["title"]) <= 256
        assert sum(len(embed[k]) for k in ("description", "title")) + len(embed["author"]["name"]) <= 6000


class TestOtherWorkItemCards:
    def test_description_update_shows_an_excerpt(self, world):
        Issue.objects.filter(pk=world["issue"].pk).update(description_stripped="Repro: " + "step " * 400)
        embed = _embed(
            m.build_message(m.DESCRIPTION_UPDATED, world["issue"].id, {"actor_id": str(world["ana"].id)}, SITE)
        )
        assert embed["author"]["name"] == "📝 ana updated the description"
        first = embed["description"].split("\n")[0]
        assert first.startswith("> Repro: step") and first.endswith("…") and len(first) < 520

    def test_deleted_work_item(self, world):
        world["issue"].delete()
        embed = _embed(
            m.build_message(m.WORK_ITEM_DELETED, world["issue"].id, {"actor_id": str(world["ana"].id)}, SITE)
        )
        assert embed["author"]["name"] == "🗑️ ana deleted a work item"
        assert embed["title"].endswith("Login page returns 500")

    def _comment(self, world):
        return IssueComment.objects.create(
            issue=world["issue"],
            project=world["project"],
            workspace=world["workspace"],
            actor=world["ana"],
            comment_html="<p>secret plan</p>",
        )

    def test_edited_comment_is_quoted(self, world):
        comment = self._comment(world)
        embed = _embed(m.build_message(m.COMMENT_UPDATED, comment.id, {"verb": "updated"}, SITE))
        assert embed["author"]["name"] == "✏️ ana edited a comment"
        assert embed["description"].startswith("> secret plan")

    def test_deleted_comment_is_announced_without_its_text(self, world):
        comment = self._comment(world)
        comment.delete()
        msg = m.build_message(
            m.COMMENT_UPDATED, comment.id, {"verb": "deleted", "actor_id": str(world["marko"].id)}, SITE
        )
        embed = _embed(msg)
        assert embed["author"]["name"] == "🗑️ marko deleted a comment"
        assert "secret plan" not in json.dumps(msg.payload)
        # And an edit that arrives after the deletion says nothing.
        assert m.build_message(m.COMMENT_UPDATED, comment.id, {"verb": "updated"}, SITE) is None

    def test_removed_attachment_is_named(self, world):
        a = _image(
            world["workspace"],
            world["project"],
            issue=world["issue"],
            entity=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        )
        a.delete()
        embed = _embed(m.build_message(m.ATTACHMENT_DELETED, a.id, {"actor_id": str(world["ana"].id)}, SITE))
        assert embed["author"]["name"] == "🗑️ ana removed an attachment"
        assert embed["description"].startswith("📎 ~~shot.png~~")
        # Without the attachment's id, the work item is still announced.
        fallback = _embed(m.build_message(m.ATTACHMENT_DELETED, world["issue"].id, {}, SITE))
        assert fallback["author"]["name"] == "🗑️ Someone removed an attachment"


class TestExcerpts:
    def test_paragraphs_and_list_items_stay_apart(self):
        html_in = "<p>How we work.</p><p>Onboarding &amp; <b>security</b></p><ul><li>one</li><li>two</li></ul><p></p>"
        assert m.html_text(html_in) == "How we work.\nOnboarding & security\none\ntwo"
        assert m.html_text("", "fallback &amp; co") == "fallback & co"

    def test_excerpt_is_still_inert(self, world):
        Issue.objects.filter(pk=world["issue"].pk).update(
            description_html="<p>@everyone see</p><p>&lt;@123456789012345678&gt; **x**</p>"
        )
        embed = _embed(m.build_message(m.DESCRIPTION_UPDATED, world["issue"].id, {}, SITE))
        lines = embed["description"].split("\n")
        assert lines[0] == "> @​everyone see"
        assert lines[1].startswith("> <​@123456789012345678") and "\\*\\*x\\*\\*" in lines[1]
