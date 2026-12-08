/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/** Same rule the API enforces (plane/utils/discord_webhook.py); used only for early feedback. */
const DISCORD_WEBHOOK_URL = /^https:\/\/discord\.com\/api\/webhooks\/\d{17,20}\/[A-Za-z0-9_-]{60,100}$/;

export const isDiscordWebhookUrl = (value: string): boolean => DISCORD_WEBHOOK_URL.test(value.trim());

export type TDiscordWebhookFormErrors = Partial<Record<"name" | "url" | "projects" | "events" | "form", string>>;

const firstMessage = (value: unknown): string | undefined => {
  if (typeof value === "string") return value;
  if (Array.isArray(value) && typeof value[0] === "string") return value[0];
  return undefined;
};

/** Field errors from the API's 400 body (`{field: [message]}`), for the Discord webhook form. */
export const parseDiscordWebhookErrors = (body: unknown): TDiscordWebhookFormErrors => {
  if (!body || typeof body !== "object") return {};
  const data = body as Record<string, unknown>;
  const errors: TDiscordWebhookFormErrors = {
    name: firstMessage(data.name),
    url: firstMessage(data.url),
    projects: firstMessage(data.projects),
    events: firstMessage(data.events),
    form: firstMessage(data.non_field_errors) ?? firstMessage(data.error),
  };
  return Object.fromEntries(Object.entries(errors).filter(([, message]) => message)) as TDiscordWebhookFormErrors;
};
