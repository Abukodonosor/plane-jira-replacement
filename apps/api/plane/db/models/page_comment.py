# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from plane.utils.html_processor import strip_tags

from .project import ProjectBaseModel


class PageComment(ProjectBaseModel):
    """
    A comment on a page. A comment without a parent starts a thread; replies point at the
    thread's first comment (one level deep). A thread can be anchored to text in the page
    through a comment mark in the document that carries anchor_id.
    """

    page = models.ForeignKey("db.Page", on_delete=models.CASCADE, related_name="page_comments")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page_comments")
    comment_html = models.TextField(blank=True, default="<p></p>")
    comment_json = models.JSONField(blank=True, default=dict)
    comment_stripped = models.TextField(blank=True, default="")
    edited_at = models.DateTimeField(null=True, blank=True)
    # Set when the author deletes a thread's first comment while it still has replies: the
    # row stays so the replies keep their thread, but its content is cleared.
    removed_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_page_comments",
    )
    # Inline comments: the id stored in the document's comment mark, and the text that was
    # selected, kept so the thread still makes sense after that text is deleted.
    anchor_id = models.UUIDField(null=True, blank=True)
    anchor_text = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = "Page Comment"
        verbose_name_plural = "Page Comments"
        db_table = "page_comments"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["page", "anchor_id"],
                condition=models.Q(deleted_at__isnull=True, anchor_id__isnull=False),
                name="page_comment_unique_anchor_when_deleted_at_null",
            )
        ]
        indexes = [models.Index(fields=["page", "parent"], name="page_comment_page_parent_idx")]

    def save(self, *args, **kwargs):
        self.comment_stripped = strip_tags(self.comment_html) if self.comment_html else ""
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.page_id} <{self.actor_id}>"


class PageCommentEdit(ProjectBaseModel):
    """The content a page comment had before one edit, newest last."""

    comment = models.ForeignKey(PageComment, on_delete=models.CASCADE, related_name="edits")
    comment_html = models.TextField(blank=True, default="<p></p>")
    comment_json = models.JSONField(blank=True, default=dict)

    class Meta:
        verbose_name = "Page Comment Edit"
        verbose_name_plural = "Page Comment Edits"
        db_table = "page_comment_edits"
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.comment_id} @ {self.created_at}"


class PageCommentMention(ProjectBaseModel):
    """A person @mentioned in a page comment. Taken from the comment's HTML on every save."""

    comment = models.ForeignKey(PageComment, on_delete=models.CASCADE, related_name="mentions")
    mentioned_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page_comment_mentions"
    )

    class Meta:
        verbose_name = "Page Comment Mention"
        verbose_name_plural = "Page Comment Mentions"
        db_table = "page_comment_mentions"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["comment", "mentioned_user"],
                condition=models.Q(deleted_at__isnull=True),
                name="page_comment_mention_unique_when_deleted_at_null",
            )
        ]

    def __str__(self):
        return f"{self.comment_id} @{self.mentioned_user_id}"


class PageCommentThreadEvent(ProjectBaseModel):
    """
    One resolve or reopen of a thread, kept so its history shows every round rather than only
    the current state (which stays on PageComment.resolved_at for quick filtering).
    """

    RESOLVED = "resolved"
    REOPENED = "reopened"

    thread = models.ForeignKey(PageComment, on_delete=models.CASCADE, related_name="thread_events")
    event = models.CharField(max_length=20, choices=((RESOLVED, "Resolved"), (REOPENED, "Reopened")))
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="page_comment_thread_events"
    )

    class Meta:
        verbose_name = "Page Comment Thread Event"
        verbose_name_plural = "Page Comment Thread Events"
        db_table = "page_comment_thread_events"
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.thread_id} {self.event}"
