/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TCycleVelocity, TProjectWorkload, TWorkloadRow } from "@plane/types";

export type TVelocityChartDatum = {
  key: string;
  name: string;
  committed: number;
  completed: number;
};

/** One bar group per ended cycle, oldest first (the API already orders them). */
export const getVelocityChartData = (velocity: TCycleVelocity | undefined): TVelocityChartDatum[] =>
  (velocity?.cycles ?? []).map((cycle) => ({
    key: cycle.id,
    name: cycle.name,
    committed: cycle.committed_work_items,
    completed: cycle.completed_work_items,
  }));

export type TWorkloadChartDatum = TWorkloadRow & {
  key: string;
  name: string;
};

export const UNASSIGNED_WORKLOAD_KEY = "unassigned";

/**
 * Assignees with the most open work first, then the unassigned bucket when it holds any work, so
 * the chart and table read top-down from "who is overloaded" to "what nobody owns".
 * `getName` lets the caller prefer the member name it already has loaded.
 */
export const getWorkloadChartData = (
  workload: TProjectWorkload | undefined,
  unassignedLabel: string,
  getName: (assigneeId: string) => string | undefined = () => undefined
): TWorkloadChartDatum[] => {
  if (!workload) return [];
  const assignees: TWorkloadChartDatum[] = [];
  for (const row of workload.assignees) {
    if (row.assignee_id === null || row.total === 0) continue;
    const name = getName(row.assignee_id) ?? row.display_name ?? row.assignee_id;
    assignees.push(Object.assign({ key: row.assignee_id, name }, row));
  }
  const sorted = assignees.toSorted((a, b) => b.total - a.total || a.name.localeCompare(b.name));
  if (workload.unassigned.total > 0)
    sorted.push(Object.assign({ key: UNASSIGNED_WORKLOAD_KEY, name: unassignedLabel }, workload.unassigned));
  return sorted;
};

/** Averages are shown with at most one decimal: 2.25 work items reads as 2.3, 4 as 4. */
export const roundToOneDecimal = (value: number): number => Math.round(value * 10) / 10;
