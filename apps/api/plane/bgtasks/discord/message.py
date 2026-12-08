# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Turn a Plane event into a Discord message (embed + image files).

Card layout, one row per line so it reads well on phones:

    🔄 ana changed the status                      (author: event icon + who + what)
    SUPA-42 · Login page returns 500                (title, links to the work item)
    🔵 Todo → 🟡 In Progress                        (what changed, when there is something)

    **Space:** SUPA-low
    **Project:** SUPA low
    **Status:** 🟡 In Progress
    **Priority:** 🟠 High
    **Assignee:** ana
    **Reporter:** marko

Only work item creation, status and assignee changes, comments and attachments are announced;
Plane sends one event per changed field and the rest (description autosaves, dates, sort order)
would flood the channel. Text from Plane is escaped so it cannot format the card or ping anyone.
Images are uploaded to Discord as files: no Plane asset URL, presigned or not, is ever sent.
"""

import html
import json
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from plane.db.models import FileAsset, Issue, IssueAssignee, IssueComment, State, User
from plane.utils.uuid import is_valid_uuid

WORK_ITEM_CREATED = "work_item_created"
STATUS_CHANGED = "status_changed"
ASSIGNEE_CHANGED = "assignee_changed"
COMMENT_CREATED = "comment_created"
ATTACHMENT_CREATED = "attachment_created"
EVENT_KINDS = (WORK_ITEM_CREATED, STATUS_CHANGED, ASSIGNEE_CHANGED, COMMENT_CREATED, ATTACHMENT_CREATED)

# Images per message, bytes per image and per message. Discord refuses uploads above 10 MiB per
# message on servers without boosts; staying under that keeps every message deliverable.
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 9 * 1024 * 1024
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif", "image/webp": "webp"}

# Discord limits are 256 (title, author) and 4096 (description); these caps stay well inside.
MAX_TITLE = 200
MAX_NAME = 80
MAX_COMMENT = 1500
MAX_DESCRIPTION = 3800

COLORS = {
    WORK_ITEM_CREATED: 0x2ECC71,
    STATUS_CHANGED: 0x3498DB,
    ASSIGNEE_CHANGED: 0x9B59B6,
    COMMENT_CREATED: 0xF1C40F,
    ATTACHMENT_CREATED: 0xE67E22,
}
PRIORITY_DOT = {"urgent": "🔴", "high": "🟠", "medium": "🟡", "low": "🔵"}
STATE_GROUP_DOT = {"backlog": "⚪", "unstarted": "🔵", "started": "🟡", "completed": "🟢", "cancelled": "⚫"}


@dataclass
class DiscordFile:
    filename: str
    content: bytes
    content_type: str


@dataclass
class DiscordMessage:
    payload: dict
    files: list = field(default_factory=list)


def classify_event(event, verb, field_name):
    """Which announced kind a Plane webhook event is, or None for events we stay quiet about."""
    if event == "issue" and verb == "created":
        return WORK_ITEM_CREATED
    if event == "issue" and verb == "updated" and field_name in ("state_id", "state"):
        return STATUS_CHANGED
    if event == "issue" and verb == "updated" and field_name in ("assignee_ids", "assignees"):
        return ASSIGNEE_CHANGED
    if event == "issue_comment" and verb == "created":
        return COMMENT_CREATED
    if event == "issue_attachment" and verb == "created":
        return ATTACHMENT_CREATED
    return None


def event_project_id(kind, event_id):
    """Project an event belongs to, for per-project subscriptions."""
    if not is_valid_uuid(str(event_id)):
        return None
    if kind == COMMENT_CREATED:
        return IssueComment.objects.filter(pk=event_id).values_list("project_id", flat=True).first()
    if kind == ATTACHMENT_CREATED:
        return FileAsset.objects.filter(pk=event_id).values_list("project_id", flat=True).first()
    return Issue.all_objects.filter(pk=event_id).values_list("project_id", flat=True).first()


# ------------------------------------------------------------------------------- text safety

_MARKDOWN_RE = re.compile(r"([\\*_~`|>#\[\]()])")
_MENTION_RE = re.compile(r"<(@[!&]?|#)(\d+)>")
_EVERYONE_RE = re.compile(r"@(everyone|here)", re.IGNORECASE)
ZWSP = "​"


def truncate(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def escape(text):
    """Make Plane text inert in Discord: no markdown, no mentions (they would not ping, since
    allowed_mentions is empty, but would still render as one).

    Mentions first: escaping markdown turns the closing `>` into `\\>`, after which the mention
    pattern no longer matches and `<@id` would be left intact."""
    text = _EVERYONE_RE.sub(lambda m: "@" + ZWSP + m.group(1), text or "")
    text = _MENTION_RE.sub(lambda m: "<" + ZWSP + m.group(1) + m.group(2) + ">", text)
    return _MARKDOWN_RE.sub(r"\\\1", text)


def inline(text, limit=MAX_NAME):
    return escape(truncate(re.sub(r"\s+", " ", str(text or "")).strip(), limit))


def quoted(text, limit=MAX_COMMENT):
    text = re.sub(r"\n{3,}", "\n\n", str(text or "").strip())
    return "\n".join("> " + escape(line) for line in truncate(text, limit).split("\n"))


def user_name(user):
    if not user:
        return None
    full = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return user.display_name or full or None


def priority_badge(priority):
    if not priority or priority == "none":
        return "⚪ None"
    return f"{PRIORITY_DOT.get(priority, '⚪')} {priority.capitalize()}"


def status_badge(state):
    if not state:
        return "—"
    name = state.name or ""
    lowered = name.lower()
    if "block" in lowered:
        dot = "🔴"
    elif "review" in lowered or "test" in lowered:
        dot = "🟣"
    else:
        dot = STATE_GROUP_DOT.get(state.group, "⚪")
    return f"{dot} {inline(name)}"


def format_size(size):
    if not size:
        return ""
    size = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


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


def _base_url(current_site):
    for candidate in (current_site, getattr(settings, "WEB_URL", None)):
        if isinstance(candidate, str) and re.match(r"^https?://", candidate):
            return candidate.rstrip("/")
    return None


def _rows(issue):
    assignees = [
        user_name(a.assignee)
        for a in IssueAssignee.objects.filter(issue_id=issue.id).select_related("assignee").order_by("created_at")
    ]
    assignees = [inline(n) for n in assignees if n]
    reporter = user_name(issue.created_by) if issue.created_by_id else None
    return [
        ("Space", inline(issue.workspace.name or issue.workspace.slug)),
        ("Project", inline(issue.project.name)),
        ("Status", status_badge(issue.state)),
        ("Priority", priority_badge(issue.priority)),
        ("Assignees" if len(assignees) > 1 else "Assignee", ", ".join(assignees) or "Unassigned"),
        ("Reporter", inline(reporter) if reporter else "—"),
    ]


def _embed(kind, headline, issue, base_url, top_lines, image_filename=None):
    key = f"{issue.project.identifier}-{issue.sequence_id}"
    name = re.sub(r"\s+", " ", issue.name or "").strip()
    rows = "\n".join(f"**{label}:** {value}" for label, value in _rows(issue))
    description = "\n".join(top_lines + ([""] if top_lines else []) + [rows])
    embed = {
        "author": {"name": truncate(headline, 250)},
        "title": truncate(f"{key} · {name}", MAX_TITLE),
        "description": truncate(description, MAX_DESCRIPTION),
        "color": COLORS[kind],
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


def _issue(issue_id):
    return (
        Issue.all_objects.select_related("project", "workspace", "state", "created_by")
        .filter(pk=issue_id, deleted_at__isnull=True)
        .first()
    )


def _names(user_ids):
    ids = [u for u in user_ids if is_valid_uuid(str(u))]
    users = {str(u.id): u for u in User.objects.filter(id__in=ids)}
    return [inline(user_name(users.get(str(u))) or "a member") for u in ids]


def _ids(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(v) for v in value] if isinstance(value, list) else []


def build_message(kind, event_id, activity, current_site=None, image_loader: Optional[Callable] = None):
    """The Discord message for one announced event, or None when its object is gone."""
    image_loader = image_loader or load_image_bytes
    activity = activity or {}
    base_url = _base_url(current_site)
    actor = (
        User.objects.filter(pk=activity.get("actor_id")).first()
        if is_valid_uuid(str(activity.get("actor_id")))
        else None
    )
    who = inline(user_name(actor) or "Someone")

    if not is_valid_uuid(str(event_id)):
        return None

    if kind in (WORK_ITEM_CREATED, STATUS_CHANGED, ASSIGNEE_CHANGED):
        issue = _issue(event_id)
        if not issue:
            return None
        top = []
        if kind == WORK_ITEM_CREATED:
            headline = f"🆕 {who} created a work item"
        elif kind == STATUS_CHANGED:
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

    if kind == COMMENT_CREATED:
        comment = IssueComment.objects.select_related("actor").filter(pk=event_id).first()
        issue = _issue(comment.issue_id) if comment else None
        if not issue:
            return None
        who = inline(user_name(comment.actor) or user_name(actor) or "Someone")
        # comment_stripped is strip_tags(comment_html): tags gone, but entities (&lt; &amp;) kept.
        text = html.unescape(comment.comment_stripped or "").strip()
        top = [quoted(text) if text else "> _(image only)_"]
        files, skipped = pick_images(comment_image_assets(comment), image_loader)
        if skipped:
            top.append(f"🖼️ {skipped} more image{'s' if skipped > 1 else ''} in Plane")
        embed = _embed(kind, f"💬 {who} commented", issue, base_url, top, files[0].filename if files else None)
        return DiscordMessage(_payload(embed, files), files)

    if kind == ATTACHMENT_CREATED:
        asset = FileAsset.objects.filter(pk=event_id, entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT).first()
        issue = _issue(asset.issue_id) if asset and asset.issue_id else None
        if not issue:
            return None
        attributes = asset.attributes or {}
        size = format_size(attributes.get("size") or asset.size)
        top = [f"📎 **{inline(attributes.get('name') or 'file', 120)}**" + (f" · {size}" if size else "")]
        files, skipped = pick_images([asset], image_loader)
        if not files:
            url = work_item_url(issue, base_url)
            top.append(f"[Open in Plane]({url})" if url else "Open the work item in Plane to view it.")
        embed = _embed(kind, f"📎 {who} attached a file", issue, base_url, top, files[0].filename if files else None)
        return DiscordMessage(_payload(embed, files), files)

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
