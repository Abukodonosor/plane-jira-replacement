# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from .base import BaseModel


class Initiative(BaseModel):
    """A workspace-level goal that groups projects and epics and rolls up their progress."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="initiatives")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="led_initiatives",
    )
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)

    class Meta:
        verbose_name = "Initiative"
        verbose_name_plural = "Initiatives"
        db_table = "initiatives"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.workspace_id} {self.name}"


class InitiativeProject(BaseModel):
    initiative = models.ForeignKey("db.Initiative", on_delete=models.CASCADE, related_name="initiative_projects")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="initiative_projects")
    # Denormalised so links can be scoped to a workspace without joining through the initiative.
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="initiative_projects")

    class Meta:
        verbose_name = "Initiative Project"
        verbose_name_plural = "Initiative Projects"
        db_table = "initiative_projects"
        ordering = ("created_at",)
        constraints = [
            # Unlinking soft-deletes the row, so only live links have to be unique.
            models.UniqueConstraint(
                fields=["initiative", "project"],
                condition=models.Q(deleted_at__isnull=True),
                name="initiative_project_unique_when_deleted_at_null",
            )
        ]

    def __str__(self):
        return f"{self.initiative_id} {self.project_id}"


class InitiativeEpic(BaseModel):
    initiative = models.ForeignKey("db.Initiative", on_delete=models.CASCADE, related_name="initiative_epics")
    # An epic is an Issue whose type is an IssueType with is_epic=True; its work items are its children.
    epic = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="initiative_epics")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="initiative_epics")

    class Meta:
        verbose_name = "Initiative Epic"
        verbose_name_plural = "Initiative Epics"
        db_table = "initiative_epics"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "epic"],
                condition=models.Q(deleted_at__isnull=True),
                name="initiative_epic_unique_when_deleted_at_null",
            )
        ]

    def __str__(self):
        return f"{self.initiative_id} {self.epic_id}"
