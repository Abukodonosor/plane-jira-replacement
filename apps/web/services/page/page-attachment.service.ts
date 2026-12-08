/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { API_BASE_URL } from "@plane/constants";
import { generateFileUploadPayload } from "@plane/services";
import type { TFileSignedURLResponse } from "@plane/types";
// services
import { APIService } from "@/services/api.service";
import { FileUploadService } from "@/services/file-upload.service";

export type TPageAttachment = { id: string; name: string; type: string; size: number; created_at: string };

export class PageAttachmentService extends APIService {
  private fileUploadService = new FileUploadService();

  constructor() {
    super(API_BASE_URL);
  }

  private path(workspaceSlug: string, projectId: string, pageId: string) {
    return `/api/workspaces/${workspaceSlug}/projects/${projectId}/pages/${pageId}/attachments/`;
  }

  downloadUrl(workspaceSlug: string, projectId: string, pageId: string, id: string) {
    return `${API_BASE_URL}${this.path(workspaceSlug, projectId, pageId)}${id}/`;
  }

  async list(workspaceSlug: string, projectId: string, pageId: string): Promise<TPageAttachment[]> {
    return this.get(this.path(workspaceSlug, projectId, pageId))
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
  }

  /** Uploads one file of any type; resolves to the new attachment's id. The server stores it
   * with a safe type, so `type` is only a label. */
  async upload(workspaceSlug: string, projectId: string, pageId: string, file: File, type: string): Promise<string> {
    const path = this.path(workspaceSlug, projectId, pageId);
    const signed: TFileSignedURLResponse = await this.post(path, { name: file.name, size: file.size, type })
      .then((response) => response?.data)
      .catch((error) => {
        throw error?.response?.data;
      });
    await this.fileUploadService.uploadFile(signed.upload_data.url, generateFileUploadPayload(signed, file));
    await this.patch(`${path}${signed.asset_id}/`).catch((error) => {
      throw error?.response?.data;
    });
    return signed.asset_id;
  }

  async remove(workspaceSlug: string, projectId: string, pageId: string, id: string): Promise<void> {
    await this.delete(`${this.path(workspaceSlug, projectId, pageId)}${id}/`).catch((error) => {
      throw error?.response?.data;
    });
  }
}
