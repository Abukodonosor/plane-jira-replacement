/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { STATE_GROUPS } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { BarChart } from "@plane/blocks/charts/bar-chart";
import { EmptyStateCompact } from "@plane/blocks/empty-state";
import type { TBarItem } from "@plane/types";
import { cn, getWorkloadChartData, roundToOneDecimal } from "@plane/utils";
// components
import AnalyticsSectionWrapper from "@/components/analytics/analytics-section-wrapper";
import { ANALYTICS_CHART_HEIGHT_CLASSNAME } from "@/components/analytics/constants";
import { ChartLoader } from "@/components/analytics/loaders";
// hooks
import { useMember } from "@/hooks/store/use-member";
// services
import { ProjectDashboardService } from "@/services/project";

const projectDashboardService = new ProjectDashboardService();

const OPEN_GROUPS = ["backlog", "unstarted", "started"] as const;
type TOpenGroup = (typeof OPEN_GROUPS)[number];
// Stack order from the top, to find which segment gets the rounded top corners.
const OPEN_GROUPS_TOP_DOWN: readonly TOpenGroup[] = ["started", "unstarted", "backlog"];

type Props = {
  workspaceSlug: string;
  projectId: string;
};

export const ProjectDashboardWorkload = observer(function ProjectDashboardWorkload(props: Props) {
  const { workspaceSlug, projectId } = props;
  const { t } = useTranslation();
  const { getUserDetails } = useMember();

  const { data, isLoading } = useSWR(
    `PROJECT_DASHBOARD_WORKLOAD_${projectId}`,
    () => projectDashboardService.getWorkload(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );

  const rows = useMemo(
    () => getWorkloadChartData(data, t("unassigned"), (id) => getUserDetails(id)?.display_name),
    [data, t, getUserDetails]
  );
  const showPoints = rows.some((row) => row.estimate_points > 0);
  // The chart only takes string and number fields; the unassigned row has a null assignee_id.
  const chartData = useMemo(
    () =>
      rows.map(({ key, name, backlog, unstarted, started, total }) => ({
        key,
        name,
        backlog,
        unstarted,
        started,
        total,
      })),
    [rows]
  );

  // Round only the top non-empty segment of each stack, like the other stacked analytics charts.
  const bars: TBarItem<TOpenGroup>[] = useMemo(() => {
    const topGroup = (datum: Record<TOpenGroup, number>) => OPEN_GROUPS_TOP_DOWN.find((group) => datum[group] > 0);
    const bottomGroup = (datum: Record<TOpenGroup, number>) => OPEN_GROUPS.find((group) => datum[group] > 0);
    return OPEN_GROUPS.map((group) => ({
      key: group,
      label: t(`workspace_projects.state.${group}`),
      stackId: "workload",
      fill: STATE_GROUPS[group].color,
      textClassName: "",
      showPercentage: false,
      showTopBorderRadius: (key: string, payload: Record<TOpenGroup, number>) => topGroup(payload) === key,
      showBottomBorderRadius: (key: string, payload: Record<TOpenGroup, number>) => bottomGroup(payload) === key,
    }));
  }, [t]);

  const renderContent = () => {
    if (isLoading) return <ChartLoader />;
    if (rows.length === 0)
      return (
        <EmptyStateCompact
          assetKey="work-item"
          assetClassName="size-20"
          rootClassName="border border-subtle px-5 py-10 md:py-16"
          title={t("project_dashboard.workload.empty")}
        />
      );
    return (
      <div className="flex flex-col gap-6">
        <BarChart
          className={cn(ANALYTICS_CHART_HEIGHT_CLASSNAME, "w-full")}
          data={chartData}
          bars={bars}
          barSize={24}
          xAxis={{ key: "name", label: t("project_dashboard.workload.assignee") }}
          yAxis={{ key: "total", label: t("project_dashboard.workload.open"), offset: -60, dx: -24 }}
          legend={{ align: "left", verticalAlign: "bottom", layout: "horizontal" }}
        />
        <div className="overflow-x-auto">
          <table className="w-full text-body-sm-regular">
            <thead className="text-tertiary">
              <tr className="border-b border-subtle">
                <th className="py-2 pr-4 text-left font-medium">{t("project_dashboard.workload.assignee")}</th>
                {OPEN_GROUPS.map((group) => (
                  <th key={group} className="px-2 py-2 text-right font-medium">
                    {t(`workspace_projects.state.${group}`)}
                  </th>
                ))}
                <th className="px-2 py-2 text-right font-medium">{t("project_dashboard.workload.open")}</th>
                {showPoints && (
                  <th className="px-2 py-2 text-right font-medium">
                    {t("project_dashboard.workload.estimate_points")}
                  </th>
                )}
                <th className="py-2 pl-2 text-right font-medium">{t("project_dashboard.workload.overdue")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key} className="border-b border-subtle last:border-b-0">
                  <td className="max-w-48 truncate py-2 pr-4">{row.name}</td>
                  {OPEN_GROUPS.map((group) => (
                    <td key={group} className="px-2 py-2 text-right">
                      {row[group]}
                    </td>
                  ))}
                  <td className="px-2 py-2 text-right font-medium">{row.total}</td>
                  {showPoints && <td className="px-2 py-2 text-right">{roundToOneDecimal(row.estimate_points)}</td>}
                  <td className={cn("py-2 pl-2 text-right", { "font-medium text-danger-primary": row.overdue > 0 })}>
                    {row.overdue}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  };

  return (
    <AnalyticsSectionWrapper title={t("project_dashboard.workload.title")} className="col-span-1">
      {renderContent()}
    </AnalyticsSectionWrapper>
  );
});
