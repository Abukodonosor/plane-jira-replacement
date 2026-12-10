/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TEpicProgress } from "@plane/types";
import { getEpicProgressSummary } from "./epic";

const progress = (overrides: Partial<TEpicProgress> = {}): TEpicProgress => ({
  epic_id: "epic",
  total_work_items: 0,
  completed_work_items: 0,
  cancelled_work_items: 0,
  total_estimate_points: 0,
  completed_estimate_points: 0,
  ...overrides,
});

describe("getEpicProgressSummary", () => {
  it("reports completed out of total work items and points", () => {
    const summary = getEpicProgressSummary(
      progress({ total_work_items: 4, completed_work_items: 1, total_estimate_points: 8, completed_estimate_points: 2 })
    );

    expect(summary).toEqual({ workItemsPercentage: 25, pointsPercentage: 25 });
  });

  it("only shows 100% once everything is done", () => {
    expect(getEpicProgressSummary(progress({ total_work_items: 3, completed_work_items: 2 })).workItemsPercentage).toBe(
      66
    );
    expect(
      getEpicProgressSummary(progress({ total_work_items: 200, completed_work_items: 199 })).workItemsPercentage
    ).toBe(99);
  });

  it("is empty for an epic without work items or points, and before progress loads", () => {
    expect(getEpicProgressSummary(progress())).toEqual({ workItemsPercentage: 0, pointsPercentage: undefined });
    expect(getEpicProgressSummary(undefined)).toEqual({ workItemsPercentage: 0, pointsPercentage: undefined });
  });
});
