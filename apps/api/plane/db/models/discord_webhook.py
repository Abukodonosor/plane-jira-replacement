# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import models

# Module imports
from .base import BaseModel


class DiscordWebhook(BaseModel):
    """A Discord channel webhook that receives formatted work item notifications.

    The webhook URL embeds a secret token (anyone holding it can post to the channel), so it is
    stored encrypted and never returned by the API: `url_hint` is what admins see, and
    `url_fingerprint` (SHA-256 of the URL) lets the same URL be rejected twice without storing
    it in the clear.
    """

    class DeliveryStatus(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="discord_webhooks")
    name = models.CharField(max_length=255)
    url_encrypted = models.TextField()
    url_hint = models.CharField(max_length=255)
    url_fingerprint = models.CharField(max_length=64)
    is_active = models.BooleanField(default=True)

    # Projects covered: every project, or only `projects`.
    all_projects = models.BooleanField(default=True)
    projects = models.ManyToManyField("db.Project", blank=True, related_name="discord_webhooks")

    # Events announced (see plane.bgtasks.discord.kinds). New kinds default to on, so existing
    # channels get them too.
    on_work_item_created = models.BooleanField(default=True)
    on_work_item_updated = models.BooleanField(default=True)  # title, priority, labels, dates, cycle...
    on_status_changed = models.BooleanField(default=True)
    on_assignee_changed = models.BooleanField(default=True)
    on_description_updated = models.BooleanField(default=True)
    on_relation_changed = models.BooleanField(default=True)  # parent / sub-items, relations, links
    on_work_item_deleted = models.BooleanField(default=True)  # deleted, archived, restored
    on_comment_created = models.BooleanField(default=True)
    on_comment_updated = models.BooleanField(default=True)  # edited or deleted
    on_attachment_created = models.BooleanField(default=True)
    on_attachment_deleted = models.BooleanField(default=True)
    # Pages: only public pages with a title are ever announced.
    on_page_created = models.BooleanField(default=True)
    on_page_updated = models.BooleanField(default=True)
    on_page_deleted = models.BooleanField(default=True)  # archived, restored, deleted
    on_page_comment_created = models.BooleanField(default=True)
    on_page_comment_resolved = models.BooleanField(default=True)
    on_work_item_moved = models.BooleanField(default=True)
    on_page_moved = models.BooleanField(default=True)

    # Outcome of the latest delivery (test messages included). Errors never contain the URL.
    last_delivery_at = models.DateTimeField(null=True, blank=True)
    last_delivery_status = models.CharField(max_length=16, choices=DeliveryStatus.choices, blank=True, default="")
    last_delivery_error = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = "Discord Webhook"
        verbose_name_plural = "Discord Webhooks"
        db_table = "discord_webhooks"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "url_fingerprint"],
                condition=models.Q(deleted_at__isnull=True),
                name="discord_webhook_unique_url_when_deleted_at_null",
            )
        ]

    def __str__(self):
        return f"{self.workspace_id} {self.name}"
