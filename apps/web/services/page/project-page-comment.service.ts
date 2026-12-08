/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type {
  TPageComment,
  TPageCommentActivity,
  TPageCommentMentionable,
  TPageCommentCreatePayload,
  TPageCommentEdit,
  TPageCommentUpdatePayload,
} from "@plane/types";
// services
import { APIService } from "@/services/api.service";

export class ProjectPageCommentService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private url(workspaceSlug: string, projectId: string, pageId: string, commentId?: string, suffix = "") {
    const base = `/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/comments/`;
    return commentId ? `${base}${commentId}/${suffix}` : base;
  }

  async fetchAll(workspaceSlug: string, projectId: string, pageId: string): Promise<TPageComment[]> {
    return this.get(this.url(workspaceSlug, projectId, pageId))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async create(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    data: TPageCommentCreatePayload
  ): Promise<TPageComment> {
    return this.post(this.url(workspaceSlug, projectId, pageId), data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async update(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    commentId: string,
    data: TPageCommentUpdatePayload
  ): Promise<TPageComment> {
    return this.patch(this.url(workspaceSlug, projectId, pageId, commentId), data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async remove(workspaceSlug: string, projectId: string, pageId: string, commentId: string): Promise<void> {
    return this.delete(this.url(workspaceSlug, projectId, pageId, commentId))
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async resolve(workspaceSlug: string, projectId: string, pageId: string, commentId: string): Promise<TPageComment> {
    return this.post(this.url(workspaceSlug, projectId, pageId, commentId, "resolve/"))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async reopen(workspaceSlug: string, projectId: string, pageId: string, commentId: string): Promise<TPageComment> {
    return this.delete(this.url(workspaceSlug, projectId, pageId, commentId, "resolve/"))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async fetchActivity(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    threadId: string
  ): Promise<TPageCommentActivity[]> {
    return this.get(this.url(workspaceSlug, projectId, pageId, threadId, "activity/"))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async fetchMentionable(workspaceSlug: string, projectId: string, pageId: string): Promise<TPageCommentMentionable[]> {
    return this.get(`${this.url(workspaceSlug, projectId, pageId)}mentionable/`)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async fetchHistory(
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    commentId: string
  ): Promise<TPageCommentEdit[]> {
    return this.get(this.url(workspaceSlug, projectId, pageId, commentId, "history/"))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }
}
