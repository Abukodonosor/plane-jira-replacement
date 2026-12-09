/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TInitiative, TInitiativeEpic, TInitiativePayload, TInitiativeProject } from "@plane/types";
import { APIService } from "@/services/api.service";

/** Workspace initiatives (workspace admins and members). */
export class InitiativeService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(workspaceSlug: string) {
    return `/api/workspaces/${workspaceSlug}/initiatives/`;
  }

  private detail(workspaceSlug: string, initiativeId: string) {
    return `${this.base(workspaceSlug)}${initiativeId}/`;
  }

  async list(workspaceSlug: string): Promise<TInitiative[]> {
    return this.get(this.base(workspaceSlug))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async retrieve(workspaceSlug: string, initiativeId: string): Promise<TInitiative> {
    return this.get(this.detail(workspaceSlug, initiativeId))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async create(workspaceSlug: string, data: TInitiativePayload): Promise<TInitiative> {
    return this.post(this.base(workspaceSlug), data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async update(workspaceSlug: string, initiativeId: string, data: TInitiativePayload): Promise<TInitiative> {
    return this.patch(this.detail(workspaceSlug, initiativeId), data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async remove(workspaceSlug: string, initiativeId: string): Promise<void> {
    return this.delete(this.detail(workspaceSlug, initiativeId))
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async listProjects(workspaceSlug: string, initiativeId: string): Promise<TInitiativeProject[]> {
    return this.get(`${this.detail(workspaceSlug, initiativeId)}projects/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async linkProject(workspaceSlug: string, initiativeId: string, projectId: string): Promise<TInitiativeProject> {
    return this.post(`${this.detail(workspaceSlug, initiativeId)}projects/`, { project_id: projectId })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async unlinkProject(workspaceSlug: string, initiativeId: string, projectId: string): Promise<void> {
    return this.delete(`${this.detail(workspaceSlug, initiativeId)}projects/${projectId}/`)
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async listEpics(workspaceSlug: string, initiativeId: string): Promise<TInitiativeEpic[]> {
    return this.get(`${this.detail(workspaceSlug, initiativeId)}epics/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** Epics of the user's projects that are not linked yet; matches name or "PROJ-12". */
  async searchEpics(workspaceSlug: string, initiativeId: string, search: string): Promise<TInitiativeEpic[]> {
    return this.get(`${this.detail(workspaceSlug, initiativeId)}epics/search/`, { params: { search } })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async linkEpic(workspaceSlug: string, initiativeId: string, epicId: string): Promise<TInitiativeEpic> {
    return this.post(`${this.detail(workspaceSlug, initiativeId)}epics/`, { epic_id: epicId })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async unlinkEpic(workspaceSlug: string, initiativeId: string, epicId: string): Promise<void> {
    return this.delete(`${this.detail(workspaceSlug, initiativeId)}epics/${epicId}/`)
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }
}
