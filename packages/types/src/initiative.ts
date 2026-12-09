/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TLogoProps } from "./common";
import type { TStateGroups } from "./state";

export type TInitiativeStatus = "planned" | "active" | "paused" | "completed";

/** Roll-up of the work items (children) of linked epics. Drafts and triage are not counted. */
export type TInitiativeProgress = {
  total_work_items: number;
  completed_work_items: number;
  total_estimate_points: number;
  completed_estimate_points: number;
};

export type TInitiative = {
  id: string;
  name: string;
  description: string;
  lead_id: string | null;
  start_date: string | null;
  target_date: string | null;
  status: TInitiativeStatus;
  workspace: string;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
  /** Covers every linked epic, also those in projects the user is not a member of. */
  progress: TInitiativeProgress;
  /** Linked projects the user is a member of. */
  project_ids: string[];
  /** Linked epics the user can see. */
  epic_ids: string[];
};

export type TInitiativePayload = Partial<
  Pick<TInitiative, "name" | "description" | "lead_id" | "start_date" | "target_date" | "status">
>;

export type TInitiativeProject = {
  id: string;
  name: string;
  identifier: string;
  logo_props: TLogoProps;
  archived_at: string | null;
  /** Roll-up of the initiative's epics in this project. */
  progress: TInitiativeProgress;
};

export type TInitiativeEpic = {
  id: string;
  name: string;
  sequence_id: number;
  project_id: string;
  project_identifier: string;
  state_id: string | null;
  state_group: TStateGroups | null;
  progress: TInitiativeProgress;
};
