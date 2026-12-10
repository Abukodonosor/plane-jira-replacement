/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TCycleVelocity, TProjectBottlenecks, TProjectWorkload } from "@plane/types";
import { APIService } from "@/services/api.service";

export type TWorkloadFilter = { cycle_id?: string; module_id?: string };
export type TBottlenecksParams = { stalled_days?: number; limit?: number };

/** Read-only analytics behind the project Dashboard page. */
export class ProjectDashboardService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  async getCycleVelocity(workspaceSlug: string, projectId: string, cycles?: number): Promise<TCycleVelocity> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/cycles/velocity/`, {
      params: cycles ? { cycles } : {},
    })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async getWorkload(workspaceSlug: string, projectId: string, filter: TWorkloadFilter = {}): Promise<TProjectWorkload> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/analytics/workload/`, { params: filter })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async getBottlenecks(
    workspaceSlug: string,
    projectId: string,
    params: TBottlenecksParams = {}
  ): Promise<TProjectBottlenecks> {
    return this.get(`/api/workspaces/${workspaceSlug}/projects/${projectId}/analytics/bottlenecks/`, { params })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }
}
