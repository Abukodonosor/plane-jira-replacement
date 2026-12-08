/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TDiscordWebhookEvent =
  | "on_work_item_created"
  | "on_status_changed"
  | "on_assignee_changed"
  | "on_comment_created"
  | "on_attachment_created"
  | "on_page_created"
  | "on_page_comment_created"
  | "on_page_comment_resolved";

/** A Discord channel webhook (Workspace settings → Discord notifications). The URL is
 * write-only: responses carry `url_hint` (token hidden), never the URL itself. */
export type TDiscordWebhook = {
  id: string;
  name: string;
  url_hint: string;
  is_active: boolean;
  all_projects: boolean;
  projects: string[];
  last_delivery_at: string | null;
  last_delivery_status: "" | "success" | "failed";
  last_delivery_error: string;
  created_at: string;
  updated_at: string;
} & Record<TDiscordWebhookEvent, boolean>;

/** Create/update payload; `url` only when setting or replacing it. */
export type TDiscordWebhookPayload = Partial<Omit<TDiscordWebhook, "id" | "url_hint" | "created_at" | "updated_at">> & {
  url?: string;
};

export type TDiscordWebhookTestResult = {
  ok: boolean;
  error: string;
  retry_after: number | null;
  last_delivery_at: string | null;
  last_delivery_status: TDiscordWebhook["last_delivery_status"];
  last_delivery_error: string;
};
