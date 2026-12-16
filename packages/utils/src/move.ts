/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TMoveDroppedType, TMoveEntry, TMovePreview, TMovePreviewItem } from "@plane/types";

export type TMovePreviewSummary = {
  itemCount: number;
  /** Items whose state isn't matched by name (they land in a different state). */
  stateChanges: TMovePreviewItem[];
  labelsKept: { item: string; from: string; to: string }[];
  labelsDropped: { item: string; from: string }[];
  dropped: { type: TMoveDroppedType; entries: TMoveEntry<TMoveDroppedType>[] }[];
  removedPeople: TMovePreview["removed_people"];
  warnings: NonNullable<TMovePreview["warnings"]>;
  /** Anything the move loses or changes beyond the project and key. */
  hasChanges: boolean;
};

// The order the preview lists what is dropped: most visible to the team first.
const DROPPED_ORDER: TMoveDroppedType[] = [
  "parent",
  "cycle",
  "module",
  "estimate",
  "work_item_type",
  "intake",
  "github_sync",
  "published",
];

/** Groups a move preview from the API into the sections the move dialog shows. */
export const summarizeMovePreview = (preview: TMovePreview): TMovePreviewSummary => {
  const stateChanges = preview.items.filter((item) => item.state && item.state.matched_by !== "name");
  const labelsKept = preview.labels
    .filter((label): label is { item: string; from: string; to: string } => label.to !== null)
    .filter((label) => label.from !== label.to);
  const labelsDropped = preview.labels.filter((label) => label.to === null).map(({ item, from }) => ({ item, from }));
  const dropped = DROPPED_ORDER.map((type) => ({
    type,
    entries: preview.dropped.filter((entry) => entry.type === type),
  })).filter((group) => group.entries.length > 0);
  const warnings = preview.warnings ?? [];

  return {
    itemCount: preview.items.length,
    stateChanges,
    labelsKept,
    labelsDropped,
    dropped,
    removedPeople: preview.removed_people,
    warnings,
    hasChanges:
      stateChanges.length + labelsKept.length + labelsDropped.length + dropped.length > 0 ||
      preview.removed_people.length + warnings.length > 0,
  };
};

const MOVE_ERROR_CODES = new Set([
  "not_found",
  "target_not_found",
  "target_forbidden",
  "source_forbidden",
  "same_project",
  "work_item_other_workspace",
  "page_other_workspace_unsupported",
  "draft",
  "archived",
  "in_intake",
  "too_many",
  "plan_changed",
  "already_in_target",
  "target_has_no_states",
]);

/** The i18n key for an error the move API answered with; unknown codes get a generic message. */
export const getMoveErrorTranslationKey = (code: string | undefined): string =>
  code && MOVE_ERROR_CODES.has(code) ? `move.errors.${code}` : "move.errors.generic";
