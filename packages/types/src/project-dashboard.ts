/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TIssuePriorities } from "./issues";
import type { TStateGroups } from "./state";

/** One ended cycle in GET .../cycles/velocity/ */
export type TCycleVelocityCycle = {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  committed_work_items: number;
  completed_work_items: number;
  completed_estimate_points: number;
};

export type TCycleVelocity = {
  cycles: TCycleVelocityCycle[];
  average_completed_work_items: number;
  average_completed_estimate_points: number;
};

/** Open work of one assignee in GET .../analytics/workload/; the unassigned bucket has no assignee. */
export type TWorkloadRow = {
  assignee_id: string | null;
  display_name: string | null;
  backlog: number;
  unstarted: number;
  started: number;
  total: number;
  overdue: number;
  estimate_points: number;
};

export type TProjectWorkload = {
  assignees: TWorkloadRow[];
  unassigned: TWorkloadRow;
};

export type TBottleneckState = {
  id: string;
  name: string;
  group: TStateGroups;
  color: string;
  open_work_items: number;
  average_age_days: number | null;
  oldest_age_days: number | null;
};

type TBottleneckWorkItem = {
  id: string;
  name: string;
  sequence_id: number;
  priority: TIssuePriorities;
  state_id: string;
  state_name: string;
};

export type TStalledWorkItem = TBottleneckWorkItem & {
  days_in_state: number;
  assignee_ids: string[];
};

/** A blocker the caller may view; blockers they may not view are only counted. */
export type TWorkItemBlocker = {
  id: string;
  name: string;
  sequence_id: number;
  project_id: string;
  project_identifier: string;
};

export type TBlockedWorkItem = TBottleneckWorkItem & {
  blockers: TWorkItemBlocker[];
  hidden_blocker_count: number;
};

export type TProjectBottlenecks = {
  states: TBottleneckState[];
  stalled: { threshold_days: number; count: number; work_items: TStalledWorkItem[] };
  blocked: { count: number; work_items: TBlockedWorkItem[] };
};
