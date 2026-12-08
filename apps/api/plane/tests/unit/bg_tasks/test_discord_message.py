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


class TestClassify:
    @pytest.mark.parametrize(
        "event,verb,field,kind",
        [
            ("issue", "created", None, m.WORK_ITEM_CREATED),
            ("issue", "updated", "state_id", m.STATUS_CHANGED),
            ("issue", "updated", "assignee_ids", m.ASSIGNEE_CHANGED),
            ("issue_comment", "created", None, m.COMMENT_CREATED),
            ("issue_attachment", "created", None, m.ATTACHMENT_CREATED),
            ("issue", "updated", "description_html", None),
            ("issue", "updated", "sort_order", None),
            ("issue", "updated", "priority", None),
            ("issue", "deleted", None, None),
            ("issue_comment", "updated", None, None),
            ("cycle", "created", None, None),
        ],
    )
    def test_only_announced_events_have_a_kind(self, event, verb, field, kind):
        assert m.classify_event(event, verb, field) == kind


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
