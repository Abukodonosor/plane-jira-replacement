# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Kinds of Discord announcements. Each subscription kind has an `on_<kind>` flag on
`DiscordWebhook`; keep this list, that model and the settings UI in step."""

# Work items
WORK_ITEM_CREATED = "work_item_created"
WORK_ITEM_UPDATED = "work_item_updated"  # title, priority, labels, dates, estimate, cycle, modules
STATUS_CHANGED = "status_changed"
ASSIGNEE_CHANGED = "assignee_changed"
DESCRIPTION_UPDATED = "description_updated"  # debounced: the editor autosaves
RELATION_CHANGED = "relation_changed"  # parent / sub-items, relations, links
WORK_ITEM_DELETED = "work_item_deleted"  # deleted, archived, restored
WORK_ITEM_MOVED = "work_item_moved"  # to another project (new key)
COMMENT_CREATED = "comment_created"
COMMENT_UPDATED = "comment_updated"  # edited or deleted
ATTACHMENT_CREATED = "attachment_created"
ATTACHMENT_DELETED = "attachment_deleted"
# Pages (public pages only)
PAGE_CREATED = "page_created"  # once it has a title
PAGE_UPDATED = "page_updated"  # debounced
PAGE_DELETED = "page_deleted"  # archived, restored, deleted
PAGE_COMMENT_CREATED = "page_comment_created"  # threads and replies
PAGE_COMMENT_RESOLVED = "page_comment_resolved"
PAGE_MOVED = "page_moved"  # to another project, possibly in another workspace

EVENT_KINDS = (
    WORK_ITEM_CREATED,
    WORK_ITEM_UPDATED,
    STATUS_CHANGED,
    ASSIGNEE_CHANGED,
    DESCRIPTION_UPDATED,
    RELATION_CHANGED,
    WORK_ITEM_DELETED,
    WORK_ITEM_MOVED,
    COMMENT_CREATED,
    COMMENT_UPDATED,
    ATTACHMENT_CREATED,
    ATTACHMENT_DELETED,
    PAGE_CREATED,
    PAGE_UPDATED,
    PAGE_DELETED,
    PAGE_COMMENT_CREATED,
    PAGE_COMMENT_RESOLVED,
    PAGE_MOVED,
)
PAGE_KINDS = (PAGE_CREATED, PAGE_UPDATED, PAGE_DELETED, PAGE_COMMENT_CREATED, PAGE_COMMENT_RESOLVED, PAGE_MOVED)
COMMENT_KINDS = (COMMENT_CREATED, COMMENT_UPDATED)
# Announced to the channels of the old project as well as the new one.
MOVE_KINDS = (WORK_ITEM_MOVED, PAGE_MOVED)

# Not a subscription: the changes of one work item save, each carrying its own kind, so a save
# that touches several fields is one message, filtered per target by the kinds it follows.
WORK_ITEM_ACTIVITY = "work_item_activity"


def subscription_flag(kind):
    return f"on_{kind}"
