/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { BadgeVariant } from "@makeplane/propel/components/badge";
import type { TInitiativeStatus } from "@plane/types";

export const INITIATIVE_STATUSES: {
  value: TInitiativeStatus;
  i18nKey: "common.planned" | "common.active" | "common.paused" | "common.completed";
  badge: BadgeVariant;
}[] = [
  { value: "planned", i18nKey: "common.planned", badge: "neutral" },
  { value: "active", i18nKey: "common.active", badge: "brand" },
  { value: "paused", i18nKey: "common.paused", badge: "warning" },
  { value: "completed", i18nKey: "common.completed", badge: "success" },
];

export const getInitiativeStatus = (status: TInitiativeStatus) =>
  INITIATIVE_STATUSES.find((option) => option.value === status) ?? INITIATIVE_STATUSES[0];
