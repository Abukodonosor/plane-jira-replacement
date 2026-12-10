/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** Progress of an epic's work items, as returned by `epics/<id>/progress/`. */
export type TEpicProgress = {
  epic_id: string;
  total_work_items: number;
  completed_work_items: number;
  cancelled_work_items: number;
  total_estimate_points: number;
  completed_estimate_points: number;
};
