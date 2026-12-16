# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Text made safe and short for Discord: Plane text cannot format a card or ping anyone."""

import html
import re

_MARKDOWN_RE = re.compile(r"([\\*_~`|>#\[\]()])")
_MENTION_RE = re.compile(r"<(@[!&]?|#)(\d+)>")
_EVERYONE_RE = re.compile(r"@(everyone|here)", re.IGNORECASE)
ZWSP = "​"

MAX_NAME = 80
MAX_COMMENT = 1500

PRIORITY_DOT = {"urgent": "🔴", "high": "🟠", "medium": "🟡", "low": "🔵"}
STATE_GROUP_DOT = {"backlog": "⚪", "unstarted": "🔵", "started": "🟡", "completed": "🟢", "cancelled": "⚫"}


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


def plain(stripped):
    """`*_stripped` fields are strip_tags(html): tags gone, but entities (&lt; &amp;) kept."""
    return html.unescape(stripped or "").strip()


_BLOCK_END_RE = re.compile(r"(<br\s*/?>|</(p|h[1-6]|li|div|blockquote|pre|tr)>)", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


def html_text(description_html, fallback=""):
    """Readable text of stored rich text, one line per paragraph or list item. Plane's
    `*_stripped` fields join paragraphs without a break ("Intro.Next"), so excerpts use the
    HTML. Output is plain text: escape it before putting it in a card."""
    if not description_html:
        return plain(fallback)
    text = _TAG_RE.sub("", _BLOCK_END_RE.sub("\n", description_html))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in html.unescape(text).split("\n")]
    return "\n".join(line for line in lines if line) or plain(fallback)


def user_name(user):
    if not user:
        return None
    full = f"{user.first_name or ''} {user.last_name or ''}".strip()
    return user.display_name or full or None


def priority_badge(priority):
    if not priority or priority == "none":
        return "⚪ None"
    return f"{PRIORITY_DOT.get(priority, '⚪')} {inline(priority.capitalize(), 20)}"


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
