/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { LinearProgress } from "@makeplane/propel/components/linear-progress";
import { useTranslation } from "@plane/i18n";
import type { TInitiativeProgress } from "@plane/types";

type Props = {
  progress: TInitiativeProgress;
  /** Also show the estimate points line, when any work item is estimated. */
  showPoints?: boolean;
};

const percentage = (completed: number, total: number) => (total > 0 ? Math.round((completed / total) * 100) : 0);

// Points can be fractional (e.g. 0.5); one decimal is enough to read a roll-up.
const formatPoints = (value: number) => String(Math.round(value * 10) / 10);

export function InitiativeProgressBar({ progress, showPoints = false }: Props) {
  const { t } = useTranslation();
  const { total_work_items, completed_work_items, total_estimate_points, completed_estimate_points } = progress;
  const workItemsLabel = t("initiative.work_items_done", { completed: completed_work_items, total: total_work_items });

  return (
    <div className="flex min-w-40 flex-col gap-1">
      <LinearProgress
        value={percentage(completed_work_items, total_work_items)}
        size="sm"
        variant={total_work_items > 0 && completed_work_items === total_work_items ? "success" : "brand"}
        aria-label={workItemsLabel}
      />
      <span className="text-caption-sm-regular text-tertiary">{workItemsLabel}</span>
      {showPoints && total_estimate_points > 0 && (
        <span className="text-caption-sm-regular text-tertiary">
          {t("initiative.points_done", {
            completed: formatPoints(completed_estimate_points),
            total: formatPoints(total_estimate_points),
          })}
        </span>
      )}
    </div>
  );
}
