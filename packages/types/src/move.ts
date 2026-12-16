/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TMoveKind = "issue" | "page";

export type TMoveDroppedType =
  | "cycle"
  | "module"
  | "parent"
  | "estimate"
  | "work_item_type"
  | "intake"
  | "github_sync"
  | "published";

/** references_stay: a page leaving its workspace mentions things that stay there. */
export type TMoveWarningType = "owner_without_access" | "hidden_children_stay" | "references_stay";

export type TMoveEntry<T extends string = string> = {
  /** The work item key or page name the entry is about. */
  item: string;
  type: T;
  name: string;
};

export type TMovePreviewItem = {
  id: string;
  name: string;
  /** Work items only. */
  old_key?: string;
  new_key?: string;
  state?: { from: string | null; to: string; matched_by: "name" | "group" | "default" };
  /** Pages only: 0 public, 1 private. */
  access?: number;
};

export type TMovePreview = {
  kind: TMoveKind;
  source: { workspace_slug: string; workspace_name?: string; project_id: string; project_identifier?: string };
  target: {
    workspace_slug: string;
    workspace_name: string;
    project_id: string;
    project_identifier: string;
    project_name: string;
  };
  items: TMovePreviewItem[];
  labels: { item: string; from: string; to: string | null }[];
  dropped: TMoveEntry<TMoveDroppedType>[];
  removed_people: TMoveEntry<"assignee" | "subscriber">[];
  warnings?: TMoveEntry<TMoveWarningType>[];
  /** Sent back with the move; the server refuses (409) if the plan changed since. */
  fingerprint: string;
};

export type TMoveRequest = {
  target_workspace_slug: string;
  target_project_id: string;
  fingerprint?: string;
};

export type TIssueMoveResult = {
  id: string;
  workspace_slug: string;
  project_id: string;
  project_identifier: string;
  sequence_id: number;
  key: string;
  moved: { id: string; old_key: string; new_key: string }[];
};

export type TPageMoveResult = {
  id: string;
  workspace_slug: string;
  project_id: string;
  moved: string[];
};

export type TMoveTargetProject = {
  id: string;
  name: string;
  identifier: string;
  logo_props: Record<string, unknown>;
};

export type TMovedItemLocation = {
  kind: TMoveKind;
  id: string;
  workspace_slug: string;
  project_id: string;
  project_identifier?: string;
  sequence_id?: number;
  key?: string;
};
