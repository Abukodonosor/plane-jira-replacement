/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type {
  TIssueMoveResult,
  TMovedItemLocation,
  TMoveKind,
  TMovePreview,
  TMoveRequest,
  TMoveTargetProject,
  TPageMoveResult,
} from "@plane/types";
import { APIService } from "@/services/api.service";

// Errors keep the HTTP status: the move dialog treats 409 (preview out of date) differently.
type TMoveError = { error?: string; code?: string; status?: number };

const toMoveError = (error: { response?: { data?: TMoveError; status?: number } }): TMoveError => ({
  ...error?.response?.data,
  status: error?.response?.status,
});

const entityPath = (kind: TMoveKind) => (kind === "issue" ? "issues" : "pages");

export class MoveService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async preview(
    kind: TMoveKind,
    workspaceSlug: string,
    projectId: string,
    entityId: string,
    data: TMoveRequest
  ): Promise<TMovePreview> {
    return this.post(
      `/api/workspaces/${workspaceSlug}/projects/${projectId}/${entityPath(kind)}/${entityId}/move/preview/`,
      data
    )
      .then((response) => response?.data)
      .catch((error) => {
        throw toMoveError(error);
      });
  }

  async move(
    kind: TMoveKind,
    workspaceSlug: string,
    projectId: string,
    entityId: string,
    data: TMoveRequest
  ): Promise<TIssueMoveResult | TPageMoveResult> {
    return this.post(
      `/api/workspaces/${workspaceSlug}/projects/${projectId}/${entityPath(kind)}/${entityId}/move/`,
      data
    )
      .then((response) => response?.data)
      .catch((error) => {
        throw toMoveError(error);
      });
  }

  async targets(workspaceSlug: string): Promise<TMoveTargetProject[]> {
    return this.get(`/api/workspaces/${workspaceSlug}/move-targets/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw toMoveError(error);
      });
  }

  /** Where an item behind an old link is now; rejects (404) when the caller can't see it there. */
  async resolve(
    workspaceSlug: string,
    params: { kind: TMoveKind; identifier?: string; project_id?: string; id?: string }
  ): Promise<TMovedItemLocation> {
    return this.get(`/api/workspaces/${workspaceSlug}/moved-items/resolve/`, { params })
      .then((response) => response?.data)
      .catch((error) => {
        throw toMoveError(error);
      });
  }
}

export type { TMoveError };
