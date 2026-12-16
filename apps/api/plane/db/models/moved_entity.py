# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import models

# Module imports
from .base import BaseModel


class MovedEntity(BaseModel):
    """Where a work item or page used to live before it was moved.

    Moves update the entity in place, so its id never changes but its project (and the
    work item key) does. Old links still name the old project or key; this row lets them
    be resolved to the current location. The current location is always read from the
    entity itself, never stored here, so later moves need no bookkeeping beyond one row
    per move, and access is decided against where the entity is now.
    """

    class EntityType(models.TextChoices):
        ISSUE = "issue", "Issue"
        PAGE = "page", "Page"

    entity_type = models.CharField(max_length=20, choices=EntityType.choices)
    entity_id = models.UUIDField(db_index=True)
    from_workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="moved_out_entities")
    from_project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="moved_out_entities")
    # The work item's number in from_project; null for pages. The old IssueSequence row
    # keeps this number reserved, so it is never issued again in that project.
    from_sequence_id = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = "Moved Entity"
        verbose_name_plural = "Moved Entities"
        db_table = "moved_entities"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["from_project", "from_sequence_id"],
                condition=models.Q(entity_type="issue", deleted_at__isnull=True),
                name="moved_entity_unique_issue_key_when_deleted_at_null",
            )
        ]
        indexes = [models.Index(fields=["entity_type", "from_project", "entity_id"], name="moved_entity_lookup_idx")]

    def __str__(self):
        return f"{self.entity_type} {self.entity_id} from {self.from_project_id}"
