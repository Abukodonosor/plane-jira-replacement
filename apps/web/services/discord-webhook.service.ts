/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import type { TDiscordWebhook, TDiscordWebhookPayload, TDiscordWebhookTestResult } from "@plane/types";
import { APIService } from "@/services/api.service";

/** Workspace settings → Discord notifications (workspace admins only). */
export class DiscordWebhookService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  private base(workspaceSlug: string) {
    return `/api/workspaces/${workspaceSlug}/discord-webhooks/`;
  }

  async list(workspaceSlug: string): Promise<TDiscordWebhook[]> {
    return this.get(this.base(workspaceSlug))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async create(workspaceSlug: string, data: TDiscordWebhookPayload): Promise<TDiscordWebhook> {
    return this.post(this.base(workspaceSlug), data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async update(workspaceSlug: string, id: string, data: TDiscordWebhookPayload): Promise<TDiscordWebhook> {
    return this.patch(`${this.base(workspaceSlug)}${id}/`, data)
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  async remove(workspaceSlug: string, id: string): Promise<void> {
    return this.delete(`${this.base(workspaceSlug)}${id}/`)
      .then(() => undefined)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** Resolves with the outcome either way: a failed test (502) still carries the error to show. */
  async sendTest(workspaceSlug: string, id: string): Promise<TDiscordWebhookTestResult> {
    return this.post(`${this.base(workspaceSlug)}${id}/test/`)
      .then((response) => response?.data)
      .catch((error) => {
        if (error?.response?.data && typeof error.response.data.ok === "boolean") return error.response.data;
        throw error?.response?.data;
      });
  }
}
