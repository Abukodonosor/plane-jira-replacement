/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TProjectWorkload, TWorkloadRow } from "@plane/types";
import {
  getVelocityChartData,
  getWorkloadChartData,
  roundToOneDecimal,
  UNASSIGNED_WORKLOAD_KEY,
} from "./project-dashboard";

const row = (assigneeId: string | null, total: number, displayName: string | null = null): TWorkloadRow => ({
  assignee_id: assigneeId,
  display_name: displayName,
  backlog: total,
  unstarted: 0,
  started: 0,
  total,
  overdue: 0,
  estimate_points: 0,
});

describe("getVelocityChartData", () => {
  it("keeps the cycle order and maps committed and completed work items", () => {
    const data = getVelocityChartData({
      cycles: [
        {
          id: "c1",
          name: "Sprint 1",
          start_date: "2026-01-01",
          end_date: "2026-01-14",
          committed_work_items: 5,
          completed_work_items: 3,
          completed_estimate_points: 8,
        },
        {
          id: "c2",
          name: "Sprint 2",
          start_date: "2026-01-15",
          end_date: "2026-01-28",
          committed_work_items: 4,
          completed_work_items: 4,
          completed_estimate_points: 6,
        },
      ],
      average_completed_work_items: 3.5,
      average_completed_estimate_points: 7,
    });

    expect(data).toEqual([
      { key: "c1", name: "Sprint 1", committed: 5, completed: 3 },
      { key: "c2", name: "Sprint 2", committed: 4, completed: 4 },
    ]);
  });

  it("is empty before the data has loaded", () => {
    expect(getVelocityChartData(undefined)).toEqual([]);
  });
});

describe("getWorkloadChartData", () => {
  const workload: TProjectWorkload = {
    assignees: [row("a", 2, "ann"), row("b", 5, "bob"), row("c", 2, "cid"), row("d", 0, "dan")],
    unassigned: row(null, 3),
  };

  it("orders assignees by open work, then by name, and puts unassigned last", () => {
    const data = getWorkloadChartData(workload, "Unassigned");

    expect(data.map((datum) => [datum.key, datum.name])).toEqual([
      ["b", "bob"],
      ["a", "ann"],
      ["c", "cid"],
      [UNASSIGNED_WORKLOAD_KEY, "Unassigned"],
    ]);
  });

  it("prefers the caller's member names and falls back to the API name", () => {
    const data = getWorkloadChartData(workload, "Unassigned", (id) => (id === "a" ? "Ann Lee" : undefined));

    expect(data.find((datum) => datum.key === "a")?.name).toBe("Ann Lee");
    expect(data.find((datum) => datum.key === "b")?.name).toBe("bob");
  });

  it("leaves out an empty unassigned bucket and missing data", () => {
    expect(getWorkloadChartData({ ...workload, unassigned: row(null, 0) }, "Unassigned").map((d) => d.key)).toEqual([
      "b",
      "a",
      "c",
    ]);
    expect(getWorkloadChartData(undefined, "Unassigned")).toEqual([]);
  });
});

describe("roundToOneDecimal", () => {
  it.each([
    [2.25, 2.3],
    [4, 4],
    [0, 0],
    [1.04, 1],
  ])("rounds %s to %s", (value, expected) => {
    expect(roundToOneDecimal(value)).toBe(expected);
  });
});
