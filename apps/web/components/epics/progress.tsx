/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { useTranslation } from "@plane/i18n";
import { EIssueServiceType } from "@plane/types";
import { getEpicProgressSummary } from "@plane/utils";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// services
import { EpicService } from "@/services/issue/epic.service";

const epicService = new EpicService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  epicId: string;
};

function ProgressBar(props: { percentage: number; label: string }) {
  return (
    <div
      role="progressbar"
      aria-label={props.label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={props.percentage}
      className="h-1.5 w-full overflow-hidden rounded-full bg-layer-3"
    >
      <div className="h-full rounded-full bg-success-primary" style={{ width: `${props.percentage}%` }} />
    </div>
  );
}

/** Completed out of total work items (and estimate points) of an epic, from the server's count. */
export const EpicProgress = observer(function EpicProgress(props: Props) {
  const { workspaceSlug, projectId, epicId } = props;
  // store hooks
  const { t } = useTranslation();
  const {
    subIssues: { stateDistributionByIssueId },
  } = useIssueDetail(EIssueServiceType.EPICS);
  // Refetch when work items are added, removed or change state group in the work items widget.
  const distribution = stateDistributionByIssueId(epicId);
  const distributionKey = distribution
    ? Object.entries(distribution)
        .map(([group, ids]) => `${group}:${ids?.length ?? 0}`)
        .join(",")
    : "";
  const { data: progress } = useSWR(`EPIC_PROGRESS_${epicId}_${distributionKey}`, () =>
    epicService.getProgress(workspaceSlug, projectId, epicId)
  );
  const summary = getEpicProgressSummary(progress);

  if (!progress) return null;

  return (
    <div className="flex flex-col gap-3 rounded-md border border-subtle p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-body-sm-semibold text-primary">{t("common.progress")}</span>
        <span className="text-body-xs-medium text-secondary">{summary.workItemsPercentage}%</span>
      </div>
      <ProgressBar percentage={summary.workItemsPercentage} label={t("common.progress")} />
      <span className="text-caption-md-regular text-tertiary">
        {/* The module progress strings are worded generically, so epics reuse their translations. */}
        {t("module.details_drawer.progress.done", {
          completed: progress.completed_work_items,
          scope: progress.total_work_items,
        })}
      </span>
      {summary.pointsPercentage !== undefined && (
        <span className="text-caption-md-regular text-tertiary">
          {t("module.details_drawer.progress.points_done", {
            completed: progress.completed_estimate_points,
            scope: progress.total_estimate_points,
          })}
        </span>
      )}
    </div>
  );
});
