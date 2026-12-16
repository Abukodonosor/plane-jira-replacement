/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TDiscordWebhookEvent } from "@plane/types";

export const DISCORD_I18N = "workspace_settings.settings.discord_notifications";

export const DISCORD_EVENT_GROUPS: { labelKey: string; events: { key: TDiscordWebhookEvent; labelKey: string }[] }[] = [
  {
    labelKey: `${DISCORD_I18N}.events_work_items`,
    events: [
      { key: "on_work_item_created", labelKey: `${DISCORD_I18N}.event_work_item_created` },
      { key: "on_status_changed", labelKey: `${DISCORD_I18N}.event_status_changed` },
      { key: "on_assignee_changed", labelKey: `${DISCORD_I18N}.event_assignee_changed` },
      { key: "on_work_item_updated", labelKey: `${DISCORD_I18N}.event_work_item_updated` },
      { key: "on_description_updated", labelKey: `${DISCORD_I18N}.event_description_updated` },
      { key: "on_relation_changed", labelKey: `${DISCORD_I18N}.event_relation_changed` },
      { key: "on_work_item_deleted", labelKey: `${DISCORD_I18N}.event_work_item_deleted` },
      { key: "on_work_item_moved", labelKey: `${DISCORD_I18N}.event_work_item_moved` },
    ],
  },
  {
    labelKey: `${DISCORD_I18N}.events_comments`,
    events: [
      { key: "on_comment_created", labelKey: `${DISCORD_I18N}.event_comment_created` },
      { key: "on_comment_updated", labelKey: `${DISCORD_I18N}.event_comment_updated` },
      { key: "on_attachment_created", labelKey: `${DISCORD_I18N}.event_attachment_created` },
      { key: "on_attachment_deleted", labelKey: `${DISCORD_I18N}.event_attachment_deleted` },
    ],
  },
  {
    labelKey: `${DISCORD_I18N}.events_pages`,
    events: [
      { key: "on_page_created", labelKey: `${DISCORD_I18N}.event_page_created` },
      { key: "on_page_updated", labelKey: `${DISCORD_I18N}.event_page_updated` },
      { key: "on_page_deleted", labelKey: `${DISCORD_I18N}.event_page_deleted` },
      { key: "on_page_moved", labelKey: `${DISCORD_I18N}.event_page_moved` },
      { key: "on_page_comment_created", labelKey: `${DISCORD_I18N}.event_page_comment_created` },
      { key: "on_page_comment_resolved", labelKey: `${DISCORD_I18N}.event_page_comment_resolved` },
    ],
  },
];

export const DISCORD_EVENT_KEYS: TDiscordWebhookEvent[] = DISCORD_EVENT_GROUPS.flatMap((group) =>
  group.events.map((event) => event.key)
);
