# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Turn a Plane event into a Discord message (embed + image files).

Card layout, one row per line so it reads well on phones:

    ✏️ ana updated the work item                   (author: event icon + who + what)
    SUPA-42 · Login page returns 500                (title, links to the work item)
    **Status:** 🔵 Todo → 🟡 In Progress            (what changed: one line per field)
    **Priority:** 🟡 Medium → 🟠 High

    **Space:** SUPA-low
    **Project:** SUPA low
    **Type:** Work item
    **Status:** 🟡 In Progress
    **Priority:** 🟠 High
    **Assignee:** ana
    **Reporter:** marko

Every field a save changes is in one message (see `changes`). Descriptions and page edits are
debounced by the caller, since the editors autosave. Text from Plane is escaped so it cannot
format the card or ping anyone, and messages are built when sent, from the current data, so a
page made private or a work item deleted in the meantime is not posted with stale content.
Images are uploaded to Discord as files: no Plane asset URL, presigned or not, is ever sent.
"""

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from plane.db.models import (
    CycleIssue,
    FileAsset,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    ModuleIssue,
    Page,
    PageComment,
    Project,
    ProjectPage,
    State,
    User,
)
from plane.utils.uuid import is_valid_uuid

from .changes import change_lines, headline as change_headline, work_item_key_link
from .kinds import (  # noqa: F401  (re-exported: callers import kinds from here)
    ASSIGNEE_CHANGED,
    ATTACHMENT_CREATED,
    ATTACHMENT_DELETED,
    COMMENT_CREATED,
    COMMENT_KINDS,
    COMMENT_UPDATED,
    DESCRIPTION_UPDATED,
    EVENT_KINDS,
    PAGE_COMMENT_CREATED,
    PAGE_COMMENT_RESOLVED,
    PAGE_CREATED,
    PAGE_DELETED,
    PAGE_KINDS,
    PAGE_MOVED,
    PAGE_UPDATED,
    RELATION_CHANGED,
    STATUS_CHANGED,
    WORK_ITEM_ACTIVITY,
    WORK_ITEM_CREATED,
    WORK_ITEM_DELETED,
    WORK_ITEM_MOVED,
    WORK_ITEM_UPDATED,
)
from .text import (  # noqa: F401  (re-exported)
    MAX_COMMENT,
    MAX_NAME,
    escape,
    format_size,
    html_text,
    inline,
    plain,
    priority_badge,
    quoted,
    status_badge,
    truncate,
    user_name,
)

# Images per message, bytes per image and per message. Discord refuses uploads above 10 MiB per
# message on servers without boosts; staying under that keeps every message deliverable.
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 9 * 1024 * 1024
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif", "image/webp": "webp"}

# Discord limits are 256 (title, author), 4096 (description) and 6000 for a whole embed; these
# caps keep every card inside them together.
MAX_TITLE = 200
MAX_AUTHOR = 250
MAX_DESCRIPTION = 3800
MAX_EXCERPT = 500
MAX_PAGE_EXCERPT = 300
# Work items listed in one message for an action on many (adding twenty to a cycle).
MAX_LISTED = 15

COLORS = {
    WORK_ITEM_CREATED: 0x2ECC71,
    WORK_ITEM_UPDATED: 0x95A5A6,
    STATUS_CHANGED: 0x3498DB,
    ASSIGNEE_CHANGED: 0x9B59B6,
    DESCRIPTION_UPDATED: 0x7F8C8D,
    RELATION_CHANGED: 0x16A085,
    WORK_ITEM_DELETED: 0xE74C3C,
    COMMENT_CREATED: 0xF1C40F,
    COMMENT_UPDATED: 0xF39C12,
    ATTACHMENT_CREATED: 0xE67E22,
    ATTACHMENT_DELETED: 0xE74C3C,
    PAGE_CREATED: 0x1ABC9C,
    PAGE_UPDATED: 0x48C9B0,
    PAGE_DELETED: 0xE74C3C,
    PAGE_COMMENT_CREATED: 0xF1C40F,
    PAGE_COMMENT_RESOLVED: 0x2ECC71,
    WORK_ITEM_MOVED: 0x5D6D7E,
    PAGE_MOVED: 0x5D6D7E,
}


@dataclass
class DiscordFile:
    filename: str
    content: bytes
    content_type: str


@dataclass
class DiscordMessage:
    payload: dict
    files: list = field(default_factory=list)


def event_project_ids(kind, event_id):
    """Projects an event belongs to, for per-project subscriptions (a page can be in several).
    Deleted objects count too: their deletion is the event."""
    if not is_valid_uuid(str(event_id)):
        return []
    if kind in (PAGE_CREATED, PAGE_UPDATED, PAGE_MOVED):
        return list(
            ProjectPage.objects.filter(page_id=event_id, deleted_at__isnull=True).values_list("project_id", flat=True)
        )
    if kind == PAGE_DELETED:
        return list(ProjectPage.all_objects.filter(page_id=event_id).values_list("project_id", flat=True).distinct())
    if kind in (PAGE_COMMENT_CREATED, PAGE_COMMENT_RESOLVED):
        return list(PageComment.objects.filter(pk=event_id).values_list("project_id", flat=True))
    project_id = event_project_id(kind, event_id)
    return [project_id] if project_id else []


def event_project_id(kind, event_id):
    """Project a work item event belongs to."""
    if not is_valid_uuid(str(event_id)):
        return None
    if kind in COMMENT_KINDS:
        return IssueComment.all_objects.filter(pk=event_id).values_list("project_id", flat=True).first()
    if kind in (ATTACHMENT_CREATED, ATTACHMENT_DELETED):
        project_id = FileAsset.all_objects.filter(pk=event_id).values_list("project_id", flat=True).first()
        if project_id:
            return project_id
    return Issue.all_objects.filter(pk=event_id).values_list("project_id", flat=True).first()


# ------------------------------------------------------------------------------------ images


def load_image_bytes(asset, max_bytes):
    """Read an image from storage, at most `max_bytes` (None when larger, missing or failing)."""
    from plane.settings.storage import S3Storage

    try:
        storage = S3Storage()
        response = storage.s3_client.get_object(
            Bucket=storage.aws_storage_bucket_name, Key=str(asset.asset.name), Range=f"bytes=0-{max_bytes}"
        )
        content = response["Body"].read(max_bytes + 1)
    except Exception:
        return None
    return content if 0 < len(content) <= max_bytes else None


def pick_images(assets, loader):
    """Images to upload (DiscordFile list) and how many were left out, within the limits."""
    files, skipped, total = [], 0, 0
    for asset in assets:
        attributes = asset.attributes or {}
        content_type = (attributes.get("type") or "").lower()
        extension = IMAGE_TYPES.get(content_type)
        declared = int(attributes.get("size") or asset.size or 0)
        if not extension:
            continue
        if len(files) >= MAX_IMAGES or declared > MAX_IMAGE_BYTES or total + declared > MAX_TOTAL_IMAGE_BYTES:
            skipped += 1
            continue
        content = loader(asset, min(MAX_IMAGE_BYTES, MAX_TOTAL_IMAGE_BYTES - total))
        if content is None:
            skipped += 1
            continue
        total += len(content)
        files.append(DiscordFile(f"image-{len(files) + 1}.{extension}", content, content_type))
    return files, skipped


_IMAGE_SRC_RE = re.compile(r"<image-component[^>]*\bsrc=\"([0-9a-fA-F-]{36})\"", re.IGNORECASE)


def comment_image_assets(comment):
    """Images embedded in a comment. Ids come from the comment HTML, but only assets of the
    comment's own workspace and project, uploaded for a comment, are used, so a crafted id
    cannot pull in another project's file. A new comment's images may not be bound to it yet
    (the editor binds them right after saving), hence `comment` may still be empty."""
    ids = [i for i in dict.fromkeys(_IMAGE_SRC_RE.findall(comment.comment_html or "")) if is_valid_uuid(i)]
    if not ids:
        return []
    assets = FileAsset.objects.filter(
        Q(comment_id=comment.id) | Q(comment_id__isnull=True),
        id__in=ids,
        workspace_id=comment.workspace_id,
        project_id=comment.project_id,
        entity_type=FileAsset.EntityTypeContext.COMMENT_DESCRIPTION,
    )
    by_id = {str(a.id): a for a in assets}
    return [by_id[i] for i in ids if i in by_id]


# ----------------------------------------------------------------------------------- message


def work_item_url(issue, base_url):
    if not base_url:
        return None
    identifier = issue.project.identifier
    return f"{base_url}/{issue.workspace.slug}/browse/{identifier}-{issue.sequence_id}/"


def _key(issue):
    return f"{issue.project.identifier}-{issue.sequence_id}"


def _issue_link(issue, base_url):
    url = work_item_url(issue, base_url)
    return f"[{_key(issue)}]({url})" if url else _key(issue)


def _base_url(current_site):
    for candidate in (current_site, getattr(settings, "WEB_URL", None)):
        if isinstance(candidate, str) and re.match(r"^https?://", candidate):
            return candidate.rstrip("/")
    return None


def _is_epic(issue):
    return bool(issue.type_id and issue.type and issue.type.is_epic)


def _type_name(issue):
    if issue.type_id and issue.type:
        return inline(issue.type.name, 40)
    return "Work item"


def _rows(issue, base_url=None, full=False):
    """The work item's current state. `full` adds what a new item is announced with."""
    assignees = [
        user_name(a.assignee)
        for a in IssueAssignee.objects.filter(issue_id=issue.id).select_related("assignee").order_by("created_at")
    ]
    assignees = [inline(n) for n in assignees if n]
    reporter = user_name(issue.created_by) if issue.created_by_id else None
    rows = [
        ("Space", inline(issue.workspace.name or issue.workspace.slug)),
        ("Project", inline(issue.project.name)),
        ("Type", _type_name(issue)),
        ("Status", status_badge(issue.state)),
        ("Priority", priority_badge(issue.priority)),
        ("Assignees" if len(assignees) > 1 else "Assignee", ", ".join(assignees) or "Unassigned"),
    ]
    if full:
        labels = sorted(
            {
                inline(name, 40)
                for name in IssueLabel.objects.filter(issue_id=issue.id).values_list("label__name", flat=True)
            }
        )
        if labels:
            rows.append(("Labels", ", ".join(labels)))
        if issue.start_date:
            rows.append(("Start date", str(issue.start_date)))
        if issue.target_date:
            rows.append(("Due date", str(issue.target_date)))
        if issue.estimate_point_id and issue.estimate_point:
            rows.append(("Estimate", inline(issue.estimate_point.value, 20)))
        if issue.parent_id and issue.parent:
            rows.append(("Parent", work_item_key_link(_key(issue.parent), base_url, issue.workspace.slug)))
        cycle = (
            CycleIssue.objects.filter(issue_id=issue.id, cycle__deleted_at__isnull=True)
            .values_list("cycle__name", flat=True)
            .first()
        )
        if cycle:
            rows.append(("Cycle", inline(cycle, 60)))
        modules = list(
            ModuleIssue.objects.filter(issue_id=issue.id, module__deleted_at__isnull=True).values_list(
                "module__name", flat=True
            )
        )
        if modules:
            rows.append(("Modules", ", ".join(inline(m, 40) for m in modules)))
    rows.append(("Reporter", inline(reporter) if reporter else "—"))
    return rows


def _embed(kind, headline, issue, base_url, top_lines, image_filename=None, full=False, color=None):
    name = re.sub(r"\s+", " ", issue.name or "").strip()
    rows = "\n".join(f"**{label}:** {value}" for label, value in _rows(issue, base_url, full))
    description = "\n".join(top_lines + ([""] if top_lines else []) + [rows])
    embed = {
        "author": {"name": truncate(headline, MAX_AUTHOR)},
        "title": truncate(f"{_key(issue)} · {name}", MAX_TITLE),
        "description": truncate(description, MAX_DESCRIPTION),
        "color": color if color is not None else COLORS[kind],
        "footer": {"text": "Plane"},
        "timestamp": timezone.now().isoformat(),
    }
    url = work_item_url(issue, base_url)
    if url:
        embed["url"] = url
    if image_filename:
        embed["image"] = {"url": f"attachment://{image_filename}"}
    return embed


def _payload(embed, files):
    payload = {"embeds": [embed], "allowed_mentions": {"parse": []}}
    if files:
        payload["attachments"] = [{"id": i, "filename": f.filename} for i, f in enumerate(files)]
    return payload


_ISSUE_RELATED = ("project", "workspace", "state", "created_by", "type", "parent__project", "estimate_point")


def _issue(issue_id, include_deleted=False):
    if not is_valid_uuid(str(issue_id)):
        return None
    issues = Issue.all_objects.select_related(*_ISSUE_RELATED).filter(pk=issue_id)
    if not include_deleted:
        issues = issues.filter(deleted_at__isnull=True)
    return issues.first()


def _names(user_ids):
    ids = [u for u in user_ids if is_valid_uuid(str(u))]
    users = {str(u.id): u for u in User.objects.filter(id__in=ids)}
    return [inline(user_name(users.get(str(u))) or "a member") for u in ids]


def _ids(value):
    import json

    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(v) for v in value] if isinstance(value, list) else []


def _actor(activity):
    actor_id = activity.get("actor_id")
    return User.objects.filter(pk=actor_id).first() if is_valid_uuid(str(actor_id)) else None


def build_message(kind, event_id, activity, current_site=None, image_loader: Optional[Callable] = None):
    """The Discord message for one announced event, or None when its object is gone."""
    if kind in PAGE_KINDS:
        return build_page_message(kind, event_id, activity, current_site)
    image_loader = image_loader or load_image_bytes
    activity = activity or {}
    base_url = _base_url(current_site)
    actor = _actor(activity)
    who = inline(user_name(actor) or "Someone")

    if not is_valid_uuid(str(event_id)):
        return None

    if kind == WORK_ITEM_ACTIVITY:
        return _activity_message(event_id, activity, who, base_url)

    if kind == WORK_ITEM_CREATED:
        issue = _issue(event_id)
        if not issue:
            return None
        text = html_text(issue.description_html, issue.description_stripped)
        top = [quoted(text, MAX_EXCERPT)] if text else []
        what = "an epic" if _is_epic(issue) else "a work item"
        embed = _embed(kind, f"🆕 {who} created {what}", issue, base_url, top, full=True)
        return DiscordMessage(_payload(embed, []))

    if kind in (STATUS_CHANGED, ASSIGNEE_CHANGED):
        # Single-field events queued before multi-field messages existed; kept so messages in
        # the queue during an upgrade are still delivered.
        issue = _issue(event_id)
        if not issue:
            return None
        top = []
        if kind == STATUS_CHANGED:
            headline = f"🔄 {who} changed the status"
            old_id = activity.get("old_value")
            old = (
                State.objects.filter(pk=old_id, project_id=issue.project_id).first()
                if is_valid_uuid(str(old_id))
                else None
            )
            top.append(
                f"{status_badge(old)} → {status_badge(issue.state)}" if old else f"→ {status_badge(issue.state)}"
            )
        else:
            headline = f"👥 {who} changed the assignees"
            before, after = _ids(activity.get("old_value")), _ids(activity.get("new_value"))
            added = [i for i in after if i not in before]
            removed = [i for i in before if i not in after]
            if added:
                top.append("➕ " + ", ".join(_names(added)))
            if removed:
                top.append("➖ " + ", ".join(_names(removed)))
        return DiscordMessage(_payload(_embed(kind, headline, issue, base_url, top), []))

    if kind == DESCRIPTION_UPDATED:
        issue = _issue(event_id)
        if not issue:
            return None
        text = html_text(issue.description_html, issue.description_stripped)
        top = [quoted(text, MAX_EXCERPT) if text else "> _(description cleared)_"]
        embed = _embed(kind, f"📝 {who} updated the description", issue, base_url, top)
        return DiscordMessage(_payload(embed, []))

    if kind == WORK_ITEM_DELETED:
        issue = _issue(event_id, include_deleted=True)
        if not issue:
            return None
        what = "an epic" if _is_epic(issue) else "a work item"
        embed = _embed(kind, f"🗑️ {who} deleted {what}", issue, base_url, [])
        return DiscordMessage(_payload(embed, []))

    if kind == WORK_ITEM_MOVED:
        return _moved_work_item_message(event_id, activity, who, base_url)

    if kind in COMMENT_KINDS:
        return _comment_message(kind, event_id, activity, actor, base_url, image_loader)

    if kind in (ATTACHMENT_CREATED, ATTACHMENT_DELETED):
        return _attachment_message(kind, event_id, activity, who, base_url, image_loader)

    return None


def _from_project(activity):
    project_id = activity.get("from_project_id")
    if not is_valid_uuid(str(project_id)):
        return None
    return Project.all_objects.select_related("workspace").filter(pk=project_id).first()


def _moved_work_item_message(event_id, activity, who, base_url):
    """A work item moved to another project of its workspace: it has a new key, and its
    sub-items moved with it (one card for the whole move)."""
    issue = _issue(event_id)
    if not issue:
        return None
    what = "an epic" if _is_epic(issue) else "a work item"
    top = []
    old_key, new_key = activity.get("old_key"), activity.get("new_key")
    if old_key and new_key:
        top.append(f"**Key:** {inline(old_key, 40)} → {inline(new_key, 40)}")
    source = _from_project(activity)
    if source:
        top.append(f"**From:** {inline(source.name)}")
    sub_items = int(activity.get("sub_items") or 0)
    if sub_items:
        top.append(f"With {sub_items} sub-item{'s' if sub_items != 1 else ''}")
    embed = _embed(WORK_ITEM_MOVED, f"🚚 {who} moved {what}", issue, base_url, top)
    return DiscordMessage(_payload(embed, []))


def _activity_message(event_id, activity, who, base_url):
    """Several field changes of one save: one card. Changes to several work items in one action
    (adding many to a cycle) become one card listing them, rather than a burst of messages."""
    changes = [c for c in activity.get("changes") or [] if isinstance(c, dict) and c.get("field") and c.get("kind")]
    for change in changes:
        change["issue_id"] = change.get("issue_id") or str(event_id)
    if not changes:
        return None
    ordered = [i for i in dict.fromkeys(c["issue_id"] for c in changes) if is_valid_uuid(i)]
    issues = {
        str(i.id): i
        for i in Issue.all_objects.select_related(*_ISSUE_RELATED).filter(pk__in=ordered, deleted_at__isnull=True)
    }
    ordered = [i for i in ordered if i in issues]
    if not ordered:
        return None
    state_ids = {c.get(k) for c in changes if c["field"] == "state" for k in ("old_id", "new_id") if c.get(k)}
    states = {str(s.id): s for s in State.all_objects.filter(pk__in=state_ids)} if state_ids else {}
    kinds = {c["kind"] for c in changes}
    color = COLORS.get(next(iter(kinds))) if len(kinds) == 1 else COLORS[WORK_ITEM_UPDATED]

    def of(issue_id):
        return [c for c in changes if c["issue_id"] == issue_id]

    if len(ordered) == 1:
        issue = issues[ordered[0]]
        mine = of(ordered[0])
        lines = change_lines(mine, states, base_url, issue.workspace.slug)
        embed = _embed(WORK_ITEM_UPDATED, change_headline(mine, who), issue, base_url, lines, color=color)
        return DiscordMessage(_payload(embed, []))

    first = issues[ordered[0]]
    rows = "\n".join(
        [
            f"**Space:** {inline(first.workspace.name or first.workspace.slug)}",
            f"**Project:** {inline(first.project.name)}",
        ]
    )
    budget = MAX_DESCRIPTION - len(rows) - 40
    blocks, used = [], 0
    for issue_id in ordered[:MAX_LISTED]:
        issue = issues[issue_id]
        lines = change_lines(of(issue_id), states, base_url, issue.workspace.slug)
        block = "\n".join(
            [f"{_issue_link(issue, base_url)} · {inline(issue.name, 60)}"] + [f"  {line}" for line in lines]
        )
        if used + len(block) + 1 > budget:
            break
        blocks.append(block)
        used += len(block) + 1
    if len(blocks) < len(ordered):
        blocks.append(f"…and {len(ordered) - len(blocks)} more")
    embed = {
        "author": {"name": truncate(f"✏️ {who} updated {len(ordered)} work items", MAX_AUTHOR)},
        "title": f"{len(ordered)} work items",
        "description": truncate("\n".join(blocks) + "\n\n" + rows, MAX_DESCRIPTION),
        "color": color,
        "footer": {"text": "Plane"},
        "timestamp": timezone.now().isoformat(),
    }
    return DiscordMessage(_payload(embed, []))


def _comment_message(kind, event_id, activity, actor, base_url, image_loader):
    deleted = kind == COMMENT_UPDATED and activity.get("verb") == "deleted"
    comments = IssueComment.all_objects.select_related("actor").filter(pk=event_id)
    if not deleted:
        comments = comments.filter(deleted_at__isnull=True)
    comment = comments.first()
    issue = _issue(comment.issue_id) if comment else None
    if not issue:
        return None
    if deleted:
        # The text is not repeated: whoever deleted it did not want it read any more.
        who = inline(user_name(actor) or "Someone")
        embed = _embed(kind, f"🗑️ {who} deleted a comment", issue, base_url, ["> _(comment deleted)_"])
        return DiscordMessage(_payload(embed, []))
    who = inline(user_name(comment.actor) or user_name(actor) or "Someone")
    text = plain(comment.comment_stripped)
    top = [quoted(text) if text else "> _(image only)_"]
    files, skipped = pick_images(comment_image_assets(comment), image_loader)
    if skipped:
        top.append(f"🖼️ {skipped} more image{'s' if skipped > 1 else ''} in Plane")
    headline = f"💬 {who} commented" if kind == COMMENT_CREATED else f"✏️ {who} edited a comment"
    embed = _embed(kind, headline, issue, base_url, top, files[0].filename if files else None)
    return DiscordMessage(_payload(embed, files), files)


def _attachment_message(kind, event_id, activity, who, base_url, image_loader):
    assets = FileAsset.all_objects.filter(pk=event_id, entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT)
    if kind == ATTACHMENT_CREATED:
        assets = assets.filter(deleted_at__isnull=True)
    asset = assets.first()
    if asset:
        issue = _issue(asset.issue_id) if asset.issue_id else None
    else:
        # A removal Plane recorded without the attachment's id: the event id is the work item.
        issue = _issue(event_id) if kind == ATTACHMENT_DELETED else None
    if not issue:
        return None
    attributes = (asset.attributes or {}) if asset else {}
    name = inline(attributes.get("name") or "file", 120)
    size = format_size(attributes.get("size") or (asset.size if asset else None))

    if kind == ATTACHMENT_DELETED:
        top = [f"📎 ~~{name}~~"] if asset else []
        embed = _embed(kind, f"🗑️ {who} removed an attachment", issue, base_url, top)
        return DiscordMessage(_payload(embed, []))

    top = [f"📎 **{name}**" + (f" · {size}" if size else "")]
    files, _skipped = pick_images([asset], image_loader)
    if not files:
        url = work_item_url(issue, base_url)
        top.append(f"[Open in Plane]({url})" if url else "Open the work item in Plane to view it.")
    embed = _embed(kind, f"📎 {who} attached a file", issue, base_url, top, files[0].filename if files else None)
    return DiscordMessage(_payload(embed, files), files)


# -------------------------------------------------------------------------------------- pages


def _page_name(page):
    return re.sub(r"\s+", " ", page.name or "").strip()


def _public_page(page_id):
    """The page if it may be announced: public, not archived, not deleted. Checked at send time,
    so a page made private after the event is never posted."""
    return (
        Page.objects.select_related("workspace", "owned_by")
        .filter(pk=page_id, access=Page.PUBLIC_ACCESS, archived_at__isnull=True, deleted_at__isnull=True)
        .first()
    )


def _named_public_page(page_id, *, archived=False, include_deleted=False):
    """A public page with a title (Untitled pages are drafts nobody named yet: never announced).
    `archived` says which archive state is required; a deletion is announced from either."""
    pages = (Page.all_objects if include_deleted else Page.objects).select_related("workspace", "owned_by")
    pages = pages.filter(pk=page_id, access=Page.PUBLIC_ACCESS)
    if not include_deleted:
        pages = pages.filter(deleted_at__isnull=True)
    if archived is not None:
        pages = pages.filter(archived_at__isnull=not archived)
    page = pages.first()
    return page if page and _page_name(page) else None


def _page_project(page, project_id=None, include_deleted=False):
    links = (ProjectPage.all_objects if include_deleted else ProjectPage.objects).select_related("project")
    links = links.filter(page_id=page.id)
    if not include_deleted:
        links = links.filter(deleted_at__isnull=True)
    if project_id:
        links = links.filter(project_id=project_id)
    link = links.order_by("created_at").first()
    return link.project if link else None


def page_url(page, project, base_url):
    if not base_url or not project:
        return None
    return f"{base_url}/{page.workspace.slug}/projects/{project.id}/pages/{page.id}/"


def _page_embed(kind, headline, page, project, base_url, top_lines):
    rows = [
        ("Space", inline(page.workspace.name or page.workspace.slug)),
        ("Project", inline(project.name) if project else "—"),
        ("Owner", inline(user_name(page.owned_by)) if page.owned_by_id and user_name(page.owned_by) else "—"),
    ]
    body = "\n".join(f"**{label}:** {value}" for label, value in rows)
    description = "\n".join(top_lines + ([""] if top_lines else []) + [body])
    title = _page_name(page) or "Untitled"
    embed = {
        "author": {"name": truncate(headline, MAX_AUTHOR)},
        "title": truncate(f"📄 {title}", MAX_TITLE),
        "description": truncate(description, MAX_DESCRIPTION),
        "color": COLORS[kind],
        "footer": {"text": "Plane"},
        "timestamp": timezone.now().isoformat(),
    }
    url = page_url(page, project, base_url)
    if url:
        embed["url"] = url
    return embed


def _page_comment(comment_id):
    return (
        PageComment.objects.select_related("actor", "resolved_by", "parent")
        .filter(pk=comment_id, removed_at__isnull=True, deleted_at__isnull=True)
        .first()
    )


def _page_comment_text(comment):
    return plain(comment.comment_stripped)


def _moved_page_message(page_id, activity, base_url):
    """A public page moved to another project. Channels of the old workspace, when it moved
    to another one, only learn that it left: not where to (people there may not belong to
    the new workspace), and no link."""
    page = _named_public_page(page_id)
    if not page:
        return None
    who = inline(user_name(_actor(activity)) or user_name(page.owned_by) or "Someone")
    source = _from_project(activity)
    child_pages = int(activity.get("child_pages") or 0)
    with_children = [f"With {child_pages} child page{'s' if child_pages != 1 else ''}"] if child_pages else []

    if activity.get("side") == "source":
        if not source:
            return None
        rows = [
            ("Space", inline(source.workspace.name or source.workspace.slug)),
            ("Project", inline(source.name)),
        ]
        embed = {
            "author": {"name": truncate(f"🚚 {who} moved a page to another workspace", MAX_AUTHOR)},
            "title": truncate(f"📄 {_page_name(page)}", MAX_TITLE),
            "description": truncate(
                "\n".join(with_children + ([""] if with_children else []) + [f"**{k}:** {v}" for k, v in rows]),
                MAX_DESCRIPTION,
            ),
            "color": COLORS[PAGE_MOVED],
            "footer": {"text": "Plane"},
            "timestamp": timezone.now().isoformat(),
        }
        return DiscordMessage(_payload(embed, []))

    project = _page_project(page)
    top = []
    if source and source.id != (project.id if project else None):
        same_workspace = source.workspace_id == page.workspace_id
        origin = inline(source.name) if same_workspace else f"{inline(source.name)} ({inline(source.workspace.name)})"
        top.append(f"**From:** {origin}")
    top += with_children
    embed = _page_embed(PAGE_MOVED, f"🚚 {who} moved a page", page, project, base_url, top)
    return DiscordMessage(_payload(embed, []))


PAGE_LIFECYCLE = {
    "archived": ("📦", "archived", True),
    "restored": ("♻️", "restored", False),
    "deleted": ("🗑️", "deleted", None),
}


def build_page_message(kind, event_id, activity, current_site=None):
    activity = activity or {}
    base_url = _base_url(current_site)
    if not is_valid_uuid(str(event_id)):
        return None

    if kind in (PAGE_CREATED, PAGE_UPDATED, PAGE_DELETED):
        verb = activity.get("verb")
        if kind == PAGE_DELETED:
            if verb not in PAGE_LIFECYCLE:
                return None
            icon, done, archived = PAGE_LIFECYCLE[verb]
            deleted = verb == "deleted"
            page = _named_public_page(event_id, archived=archived, include_deleted=deleted)
            if not page:
                return None
            project = _page_project(page, include_deleted=deleted)
        else:
            page = _named_public_page(event_id)
            if not page:
                return None
            project = _page_project(page)
        who = inline(user_name(_actor(activity)) or user_name(page.owned_by) or "Someone")
        if kind == PAGE_DELETED:
            embed = _page_embed(kind, f"{icon} {who} {done} a page", page, project, base_url, [])
            return DiscordMessage(_payload(embed, []))
        text = html_text(page.description_html, page.description_stripped)
        top = [quoted(text, MAX_PAGE_EXCERPT)] if text else []
        headline = f"📄 {who} created a page" if kind == PAGE_CREATED else f"📝 {who} updated a page"
        old_name = re.sub(r"\s+", " ", str(activity.get("old_name") or "")).strip()
        if kind == PAGE_UPDATED and old_name and old_name != _page_name(page):
            top.insert(0, f"**Title:** {inline(old_name, 120)} → {inline(_page_name(page), 120)}")
        embed = _page_embed(kind, headline, page, project, base_url, top)
        return DiscordMessage(_payload(embed, []))

    if kind == PAGE_MOVED:
        return _moved_page_message(event_id, activity, base_url)

    comment = _page_comment(event_id)
    page = _public_page(comment.page_id) if comment else None
    if not page:
        return None
    project = _page_project(page, comment.project_id)

    if kind == PAGE_COMMENT_CREATED:
        who = inline(user_name(comment.actor) or "Someone")
        text = _page_comment_text(comment)
        top = []
        if comment.parent_id:
            top.append("↳ reply in a thread")
        elif (comment.anchor_text or "").strip():
            top.append(f"On: “{inline(comment.anchor_text, 120)}”")
        top.append(quoted(text) if text else "> _(empty)_")
        mentioned = [
            inline(user_name(m.mentioned_user))
            for m in comment.mentions.select_related("mentioned_user").filter(deleted_at__isnull=True)
            if user_name(m.mentioned_user)
        ]
        if mentioned:
            top.append("**Mentioned:** " + ", ".join(dict.fromkeys(mentioned)))
        headline = f"💬 {who} replied on a page" if comment.parent_id else f"💬 {who} commented on a page"
        embed = _page_embed(kind, headline, page, project, base_url, top)
        return DiscordMessage(_payload(embed, []))

    if kind == PAGE_COMMENT_RESOLVED:
        if comment.resolved_at is None:
            return None  # reopened again before we got to it
        who = inline(user_name(comment.resolved_by) or "Someone")
        text = _page_comment_text(comment)
        top = [quoted(text, 300) if text else "> _(empty)_"]
        embed = _page_embed(kind, f"✅ {who} resolved a comment", page, project, base_url, top)
        return DiscordMessage(_payload(embed, []))

    return None


def test_message(workspace, base_url=None):
    """A harmless message admins send from settings to check the connection."""
    url = _base_url(base_url)
    lines = [
        "This channel will receive Plane notifications.",
        "",
        f"**Space:** {inline(workspace.name or workspace.slug)}",
    ]
    embed = {
        "author": {"name": "✅ Plane is connected"},
        "title": "Test message",
        "description": "\n".join(lines),
        "color": COLORS[WORK_ITEM_CREATED],
        "footer": {"text": "Plane"},
        "timestamp": timezone.now().isoformat(),
    }
    if url:
        embed["url"] = f"{url}/{workspace.slug}/"
    return DiscordMessage(_payload(embed, []))
