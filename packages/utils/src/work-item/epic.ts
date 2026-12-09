/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TEpicProgress } from "@plane/types";

export type TEpicProgressSummary = {
  /** Share of work items completed, 0-100, rounded down so 100 only shows when all are done. */
  workItemsPercentage: number;
  /** Share of estimate points completed, or undefined when no work item has points. */
  pointsPercentage: number | undefined;
};

const percentage = (part: number, whole: number) => (whole > 0 ? Math.floor((part / whole) * 100) : 0);

export const getEpicProgressSummary = (progress: TEpicProgress | undefined): TEpicProgressSummary => ({
  workItemsPercentage: progress ? percentage(progress.completed_work_items, progress.total_work_items) : 0,
  pointsPercentage:
    progress && progress.total_estimate_points > 0
      ? percentage(progress.completed_estimate_points, progress.total_estimate_points)
      : undefined,
});
