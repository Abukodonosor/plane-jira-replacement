# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Work item changes, as recorded in the activity feed, turned into Discord lines.

`issue_activity` records one `IssueActivity` row per changed field of a save (and one per label,
assignee, cycle, relation...). `change_from_row` keeps what a message needs from a row, short
and without HTML, so it can travel in Celery task arguments; `change_lines` renders a save's
changes as one line per field, e.g. `**Priority:** 🟡 Medium → 🔴 Urgent`.
"""

import re

from plane.utils.uuid import is_valid_uuid

from .kinds import ASSIGNEE_CHANGED, RELATION_CHANGED, STATUS_CHANGED, WORK_ITEM_DELETED, WORK_ITEM_UPDATED
from .text import inline, priority_badge, status_badge, truncate

# Longest old/new value kept from a row: names, dates, URLs. Rendering truncates further.
MAX_VALUE = 300
MAX_VALUE_SHOWN = 120

RELATION_LABELS = {
    "blocked_by": "Blocked by",
    "blocking": "Blocking",
    "relates_to": "Relates to",
    "duplicate": "Duplicate of",
    "start_before": "Starts before",
    "start_after": "Starts after",
    "finish_before": "Finishes before",
    "finish_after": "Finishes after",
    "implemented_by": "Implemented by",
    "implements": "Implements",
}

# Field of an activity row → the subscription kind it belongs to. Fields not listed (sort order,
# reactions, votes...) are never announced. Descriptions are debounced separately.
FIELD_KINDS = {
    "state": STATUS_CHANGED,
    "assignees": ASSIGNEE_CHANGED,
    "name": WORK_ITEM_UPDATED,
    "priority": WORK_ITEM_UPDATED,
    "labels": WORK_ITEM_UPDATED,
    "start_date": WORK_ITEM_UPDATED,
    "target_date": WORK_ITEM_UPDATED,
    "cycles": WORK_ITEM_UPDATED,
    "modules": WORK_ITEM_UPDATED,
    "parent": RELATION_CHANGED,
    "link": RELATION_CHANGED,
    "archived_at": WORK_ITEM_DELETED,
    **{relation: RELATION_CHANGED for relation in RELATION_LABELS},
}

FIELD_LABELS = {
    "state": "Status",
    "assignees": "Assignees",
    "name": "Title",
    "priority": "Priority",
    "labels": "Labels",
    "start_date": "Start date",
    "target_date": "Due date",
    "estimate": "Estimate",
    "cycles": "Cycle",
    "modules": "Modules",
    "parent": "Parent",
    "link": "Link",
    **RELATION_LABELS,
}

# Display order: the fields people scan for first.
FIELD_ORDER = [
    "archived_at",
    "state",
    "assignees",
    "name",
    "priority",
    "labels",
    "start_date",
    "target_date",
    "estimate",
    "cycles",
    "modules",
    "parent",
    *RELATION_LABELS,
    "link",
]

_KEY_RE = re.compile(r"^[A-Za-z0-9]{1,20}-\d{1,9}$")
_URL_RE = re.compile(r"^https?://[^\s<>()\[\]`\"']{1,500}$", re.IGNORECASE)


def field_of(raw_field):
    """Estimate rows are `estimate_points`, `estimate_categories`...: one field for display."""
    raw_field = raw_field or ""
    return "estimate" if raw_field.startswith("estimate_") else raw_field


def kind_of(raw_field):
    field = field_of(raw_field)
    if field == "estimate":
        return WORK_ITEM_UPDATED
    return FIELD_KINDS.get(field)


def _id(value):
    return str(value) if value and is_valid_uuid(str(value)) else None


def change_from_row(row):
    """A compact, JSON-safe change from an `IssueActivity` row, or None if not announced."""
    kind = kind_of(row.field)
    if not kind:
        return None
    return {
        "kind": kind,
        "issue_id": str(row.issue_id) if row.issue_id else None,
        "field": field_of(row.field),
        "verb": row.verb or "updated",
        "old": truncate(str(row.old_value or ""), MAX_VALUE),
        "new": truncate(str(row.new_value or ""), MAX_VALUE),
        "old_id": _id(row.old_identifier),
        "new_id": _id(row.new_identifier),
    }


# ----------------------------------------------------------------------------------- rendering


def _value(text):
    text = (text or "").strip()
    return inline(text, MAX_VALUE_SHOWN) if text else "—"


def work_item_key_link(key, base_url, workspace_slug):
    """`SUPA-12` as a link to that work item (the key comes from Plane, but is checked anyway)."""
    key = (key or "").strip()
    if not key:
        return "—"
    if not _KEY_RE.match(key):
        return inline(key, 40)
    if not base_url:
        return key
    return f"[{key}]({base_url}/{workspace_slug}/browse/{key}/)"


def url_link(url):
    """A link a user saved on a work item: clickable only when it is a plain http(s) URL."""
    url = (url or "").strip()
    if not url:
        return "—"
    if _URL_RE.match(url):
        label = re.sub(r"^https?://", "", url, flags=re.IGNORECASE)
        return f"[{inline(label, 80)}]({url})"
    return inline(url, MAX_VALUE_SHOWN)


def _date(value):
    value = (value or "").strip()
    return inline(value[:10], 10) if value else "—"


def _added_removed(changes, render=_value):
    """➕/➖ lists for multi-value fields (labels, assignees, modules, relations)."""
    added = [render(c["new"]) for c in changes if c["new"] and not c["old"]]
    removed = [render(c["old"]) for c in changes if c["old"] and not c["new"]]
    moved = [f"{render(c['old'])} → {render(c['new'])}" for c in changes if c["old"] and c["new"]]
    parts = []
    if added:
        parts.append("➕ " + ", ".join(dict.fromkeys(added)))
    if removed:
        parts.append("➖ " + ", ".join(dict.fromkeys(removed)))
    parts.extend(moved)
    return " · ".join(parts)


def _archive_line(change):
    if change["new"] == "restore":
        return "♻️ **Restored** from the archive"
    if change["new"] == "archive":
        return "📦 **Archived** automatically"
    return "📦 **Archived**"


def change_lines(changes, states=None, base_url=None, workspace_slug=""):
    """One line per changed field. `states` maps state ids to `State`s for status badges."""
    states = states or {}
    by_field = {}
    for change in changes:
        by_field.setdefault(change["field"], []).append(change)

    lines = []
    for field in sorted(by_field, key=lambda f: FIELD_ORDER.index(f) if f in FIELD_ORDER else len(FIELD_ORDER)):
        group = by_field[field]
        first, last = group[0], group[-1]
        label = FIELD_LABELS.get(field, field)
        if field == "archived_at":
            line = _archive_line(last)
        elif field == "state":
            old = states.get(first["old_id"])
            new = states.get(last["new_id"])
            before = status_badge(old) if old else _value(first["old"])
            after = status_badge(new) if new else _value(last["new"])
            line = f"**{label}:** {before} → {after}"
        elif field == "priority":
            line = f"**{label}:** {priority_badge(first['old'])} → {priority_badge(last['new'])}"
        elif field in ("start_date", "target_date"):
            line = f"**{label}:** {_date(first['old'])} → {_date(last['new'])}"
        elif field in ("name", "estimate"):
            line = f"**{label}:** {_value(first['old'])} → {_value(last['new'])}"
        elif field == "parent":
            before = work_item_key_link(first["old"], base_url, workspace_slug)
            after = work_item_key_link(last["new"], base_url, workspace_slug)
            line = f"**{label}:** {before} → {after}"
        elif field in RELATION_LABELS:
            line = f"**{label}:** " + _added_removed(
                group, lambda key: work_item_key_link(key, base_url, workspace_slug)
            )
        elif field == "link":
            line = f"**{label}:** " + _added_removed(group, url_link)
        else:
            line = f"**{label}:** " + _added_removed(group)
        lines.append(line)
    return lines


HEADLINES = {
    "state": "🔄 {who} changed the status",
    "assignees": "👥 {who} changed the assignees",
    "name": "✏️ {who} renamed the work item",
    "priority": "🚩 {who} changed the priority",
    "labels": "🏷️ {who} changed the labels",
    "start_date": "📅 {who} changed the start date",
    "target_date": "📅 {who} changed the due date",
    "estimate": "🎯 {who} changed the estimate",
    "cycles": "🔁 {who} changed the cycle",
    "modules": "🧱 {who} changed the modules",
    "parent": "🧩 {who} changed the parent",
    "link": "🔗 {who} changed the links",
}


def headline(changes, who):
    """What happened, in a few words: specific for one field, general for several."""
    fields = list(dict.fromkeys(c["field"] for c in changes))
    if len(fields) != 1:
        return f"✏️ {who} updated the work item"
    field = fields[0]
    if field == "archived_at":
        last = changes[-1]["new"]
        if last == "restore":
            return f"♻️ {who} restored the work item"
        return "📦 Plane archived the work item" if last == "archive" else f"📦 {who} archived the work item"
    if field in RELATION_LABELS:
        return f"🔗 {who} changed the relations"
    if field == "link":
        verbs = {c["verb"] for c in changes}
        if verbs == {"created"}:
            return f"🔗 {who} added a link"
        if verbs == {"deleted"}:
            return f"🔗 {who} removed a link"
    if field == "parent" and len(changes) == 1:
        change = changes[0]
        if change["new"] and not change["old"]:
            return f"🧩 {who} made this a sub-item"
        if change["old"] and not change["new"]:
            return f"🧩 {who} removed the parent"
    return HEADLINES.get(field, "✏️ {who} updated the work item").format(who=who)
