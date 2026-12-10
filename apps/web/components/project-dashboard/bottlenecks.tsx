/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import Link from "next/link";
import useSWR from "swr";
// plane imports
import { useTranslation } from "@plane/i18n";
import { EmptyStateCompact } from "@plane/blocks/empty-state";
import { Loader } from "@plane/blocks/skeleton";
import type { TBlockedWorkItem, TStalledWorkItem } from "@plane/types";
import { generateWorkItemLink } from "@plane/utils";
// components
import AnalyticsSectionWrapper from "@/components/analytics/analytics-section-wrapper";
// services
import { ProjectDashboardService } from "@/services/project";

const projectDashboardService = new ProjectDashboardService();

type Props = {
  workspaceSlug: string;
  projectId: string;
  projectIdentifier: string;
};

type TWorkItemRef = { id: string; name: string; sequence_id: number; project_id: string; project_identifier: string };

function WorkItemLink({ workspaceSlug, workItem }: { workspaceSlug: string; workItem: TWorkItemRef }) {
  const href = generateWorkItemLink({
    workspaceSlug,
    projectId: workItem.project_id,
    issueId: workItem.id,
    projectIdentifier: workItem.project_identifier,
    sequenceId: workItem.sequence_id,
  });
  return (
    <Link href={href} className="flex min-w-0 items-center gap-2 hover:underline">
      <span className="shrink-0 text-tertiary">
        {workItem.project_identifier}-{workItem.sequence_id}
      </span>
      <span className="truncate">{workItem.name}</span>
    </Link>
  );
}

function ListLoader() {
  return (
    <Loader className="flex w-full flex-col gap-3">
      {Array.from({ length: 4 }, (_, index) => (
        // oxlint-disable-next-line react/no-array-index-key
        <Loader.Item key={index} height="20px" width="100%" />
      ))}
    </Loader>
  );
}

function EmptyList({ title }: { title: string }) {
  return (
    <EmptyStateCompact
      assetKey="work-item"
      assetClassName="size-16"
      rootClassName="border border-subtle px-5 py-8"
      title={title}
    />
  );
}

export function ProjectDashboardBottlenecks(props: Props) {
  const { workspaceSlug, projectId, projectIdentifier } = props;
  const { t } = useTranslation();

  const { data, isLoading } = useSWR(
    `PROJECT_DASHBOARD_BOTTLENECKS_${projectId}`,
    () => projectDashboardService.getBottlenecks(workspaceSlug, projectId),
    { revalidateOnFocus: false }
  );

  const days = (value: number | null) =>
    value === null ? "-" : t("project_dashboard.bottlenecks.days", { count: value });
  const ownWorkItem = (workItem: TStalledWorkItem | TBlockedWorkItem): TWorkItemRef => ({
    ...workItem,
    project_id: projectId,
    project_identifier: projectIdentifier,
  });
  const showing = (shown: number, total: number) =>
    total > shown && (
      <p className="mt-2 text-body-xs-regular text-tertiary">
        {t("project_dashboard.bottlenecks.showing", { shown, total })}
      </p>
    );

  return (
    <div className="grid grid-cols-1 gap-10 xl:grid-cols-2">
      <AnalyticsSectionWrapper title={t("project_dashboard.bottlenecks.states.title")} className="xl:col-span-2">
        <p className="-mt-4 mb-4 text-body-sm-regular text-tertiary">
          {t("project_dashboard.bottlenecks.states.description")}
        </p>
        {isLoading || !data ? (
          <ListLoader />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-body-sm-regular">
              <thead className="text-tertiary">
                <tr className="border-b border-subtle">
                  <th className="py-2 pr-4 text-left font-medium">{t("state")}</th>
                  <th className="px-2 py-2 text-right font-medium">
                    {t("project_dashboard.bottlenecks.states.open_work_items")}
                  </th>
                  <th className="px-2 py-2 text-right font-medium">
                    {t("project_dashboard.bottlenecks.states.average_age")}
                  </th>
                  <th className="py-2 pl-2 text-right font-medium">
                    {t("project_dashboard.bottlenecks.states.oldest")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.states.map((state) => (
                  <tr key={state.id} className="border-b border-subtle last:border-b-0">
                    <td className="py-2 pr-4">
                      <div className="flex items-center gap-2">
                        <span
                          aria-hidden
                          className="size-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: state.color }}
                        />
                        <span className="truncate">{state.name}</span>
                      </div>
                    </td>
                    <td className="px-2 py-2 text-right">{state.open_work_items}</td>
                    <td className="px-2 py-2 text-right">{days(state.average_age_days)}</td>
                    <td className="py-2 pl-2 text-right">{days(state.oldest_age_days)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AnalyticsSectionWrapper>

      <AnalyticsSectionWrapper title={t("project_dashboard.bottlenecks.stalled.title")}>
        <p className="-mt-4 mb-4 text-body-sm-regular text-tertiary">
          {t("project_dashboard.bottlenecks.stalled.description", { count: data?.stalled.threshold_days ?? 7 })}
        </p>
        {isLoading || !data ? (
          <ListLoader />
        ) : data.stalled.work_items.length === 0 ? (
          <EmptyList title={t("project_dashboard.bottlenecks.stalled.empty")} />
        ) : (
          <>
            <ul className="flex flex-col divide-y divide-subtle">
              {data.stalled.work_items.map((workItem) => (
                <li key={workItem.id} className="flex items-center justify-between gap-4 py-2 text-body-sm-regular">
                  <WorkItemLink workspaceSlug={workspaceSlug} workItem={ownWorkItem(workItem)} />
                  <span className="shrink-0 text-tertiary">
                    {workItem.state_name} · {days(workItem.days_in_state)}
                  </span>
                </li>
              ))}
            </ul>
            {showing(data.stalled.work_items.length, data.stalled.count)}
          </>
        )}
      </AnalyticsSectionWrapper>

      <AnalyticsSectionWrapper title={t("project_dashboard.bottlenecks.blocked.title")}>
        <p className="-mt-4 mb-4 text-body-sm-regular text-tertiary">
          {t("project_dashboard.bottlenecks.blocked.description")}
        </p>
        {isLoading || !data ? (
          <ListLoader />
        ) : data.blocked.work_items.length === 0 ? (
          <EmptyList title={t("project_dashboard.bottlenecks.blocked.empty")} />
        ) : (
          <>
            <ul className="flex flex-col divide-y divide-subtle">
              {data.blocked.work_items.map((workItem) => (
                <li key={workItem.id} className="flex flex-col gap-1 py-2 text-body-sm-regular">
                  <div className="flex items-center justify-between gap-4">
                    <WorkItemLink workspaceSlug={workspaceSlug} workItem={ownWorkItem(workItem)} />
                    <span className="shrink-0 text-tertiary">{workItem.state_name}</span>
                  </div>
                  <div className="flex flex-col gap-1 pl-4 text-body-xs-regular text-secondary">
                    <span className="text-tertiary">{t("project_dashboard.bottlenecks.blocked.blocked_by")}</span>
                    {workItem.blockers.map((blocker) => (
                      <WorkItemLink key={blocker.id} workspaceSlug={workspaceSlug} workItem={blocker} />
                    ))}
                    {workItem.hidden_blocker_count > 0 && (
                      <span className="text-tertiary">
                        {t("project_dashboard.bottlenecks.blocked.hidden_blockers", {
                          count: workItem.hidden_blocker_count,
                        })}
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            {showing(data.blocked.work_items.length, data.blocked.count)}
          </>
        )}
      </AnalyticsSectionWrapper>
    </div>
  );
}
