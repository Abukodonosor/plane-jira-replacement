/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import useSWR from "swr";
// plane imports
import { useTranslation } from "@plane/i18n";
import { BarChart } from "@plane/blocks/charts/bar-chart";
import { EmptyStateCompact } from "@plane/blocks/empty-state";
import type { TBarItem } from "@plane/types";
import { cn, getVelocityChartData, roundToOneDecimal } from "@plane/utils";
// components
import AnalyticsSectionWrapper from "@/components/analytics/analytics-section-wrapper";
import { ANALYTICS_CHART_HEIGHT_CLASSNAME } from "@/components/analytics/constants";
import { ChartLoader } from "@/components/analytics/loaders";
// hooks
import { useAppRouter } from "@/hooks/use-app-router";
// services
import { ProjectDashboardService } from "@/services/project";

const projectDashboardService = new ProjectDashboardService();

type TVelocityBarKey = "committed" | "completed";
const VELOCITY_BAR_COLORS: Record<TVelocityBarKey, string> = { committed: "#8F95A3", completed: "#198038" };

type Props = {
  workspaceSlug: string;
  projectId: string;
  isCycleViewEnabled: boolean;
  canEditProjectFeatures: boolean;
};

export function ProjectDashboardVelocity(props: Props) {
  const { workspaceSlug, projectId, isCycleViewEnabled, canEditProjectFeatures } = props;
  const { t } = useTranslation();
  const router = useAppRouter();

  // Cycles off means the endpoint has nothing to measure, so don't ask it.
  const { data, isLoading } = useSWR(
    isCycleViewEnabled ? `PROJECT_DASHBOARD_VELOCITY_${projectId}` : null,
    () => projectDashboardService.getCycleVelocity(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );

  const chartData = useMemo(() => getVelocityChartData(data), [data]);
  const bars = useMemo(
    () =>
      (["committed", "completed"] as const).map(
        (key): TBarItem<TVelocityBarKey> => ({
          key,
          label: t(`project_dashboard.velocity.${key}`),
          // separate stacks draw committed and completed side by side
          stackId: key,
          fill: VELOCITY_BAR_COLORS[key],
          textClassName: "",
          showPercentage: false,
          showTopBorderRadius: () => true,
          showBottomBorderRadius: () => true,
        })
      ),
    [t]
  );

  const renderContent = () => {
    if (!isCycleViewEnabled)
      return (
        <EmptyStateCompact
          assetKey="unknown"
          assetClassName="size-20"
          rootClassName="border border-subtle px-5 py-10 md:py-16"
          title={t("project_dashboard.velocity.cycles_disabled.title")}
          description={t("project_dashboard.velocity.cycles_disabled.description")}
          actions={[
            {
              label: t("project_dashboard.velocity.cycles_disabled.action"),
              variant: "primary",
              disabled: !canEditProjectFeatures,
              onClick: () => router.push(`/${workspaceSlug}/settings/projects/${projectId}/features`),
            },
          ]}
        />
      );
    if (isLoading) return <ChartLoader />;
    if (chartData.length === 0)
      return (
        <EmptyStateCompact
          assetKey="unknown"
          assetClassName="size-20"
          rootClassName="border border-subtle px-5 py-10 md:py-16"
          title={t("project_dashboard.velocity.empty.title")}
          description={t("project_dashboard.velocity.empty.description")}
        />
      );
    const averagePoints = roundToOneDecimal(data?.average_completed_estimate_points ?? 0);
    return (
      <>
        <p className="mb-4 text-body-sm-regular text-tertiary">
          {t("project_dashboard.velocity.average_work_items", {
            count: roundToOneDecimal(data?.average_completed_work_items ?? 0),
          })}
          {averagePoints > 0 && ` · ${t("project_dashboard.velocity.average_points", { count: averagePoints })}`}
        </p>
        <BarChart
          className={cn(ANALYTICS_CHART_HEIGHT_CLASSNAME, "w-full")}
          data={chartData}
          bars={bars}
          barSize={24}
          xAxis={{ key: "name", label: t("project_dashboard.velocity.cycle") }}
          yAxis={{ key: "committed", label: t("work_items"), offset: -60, dx: -24 }}
          legend={{ align: "left", verticalAlign: "bottom", layout: "horizontal" }}
        />
      </>
    );
  };

  return (
    <AnalyticsSectionWrapper title={t("project_dashboard.velocity.title")} className="col-span-1">
      {renderContent()}
    </AnalyticsSectionWrapper>
  );
}
