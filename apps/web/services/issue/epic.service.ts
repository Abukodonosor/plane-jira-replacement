/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

// plane imports
import { API_BASE_URL } from "@plane/constants";
import type { TEpicProgress } from "@plane/types";
// services
import { APIService } from "@/services/api.service";

/** Epic-only endpoints; everything shared with work items goes through `IssueService(EPICS)`. */
export class EpicService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async getProgress(workspaceSlug: string, projectId: string, epicId: string): Promise<TEpicProgress> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/epics/${epicId}/progress/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }
}
