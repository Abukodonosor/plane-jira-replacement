/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { Badge } from "@makeplane/propel/components/badge";
import { EpicOutline, InitiativeOutline, ProjectsOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
import type { TInitiative } from "@plane/types";
import { renderFormattedDate } from "@plane/utils";
// hooks
import { useMember } from "@/hooks/store/use-member";
// local
import { getInitiativeStatus } from "./constants";
import { InitiativeProgressBar } from "./progress";

type Props = {
  workspaceSlug: string;
  initiative: TInitiative;
};

export const InitiativeListItem = observer(function InitiativeListItem({ workspaceSlug, initiative }: Props) {
  const { t } = useTranslation();
  const { getUserDetails } = useMember();
  const status = getInitiativeStatus(initiative.status);
  const lead = initiative.lead_id ? getUserDetails(initiative.lead_id) : undefined;
  const dates = [initiative.start_date, initiative.target_date].map((date) => (date ? renderFormattedDate(date) : "…"));

  return (
    <Link
      href={`/${workspaceSlug}/initiatives/${initiative.id}`}
      className="flex items-center gap-4 border-b border-subtle px-6 py-4 hover:bg-layer-1"
    >
      <InitiativeOutline className="size-4 flex-shrink-0 text-tertiary" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="truncate text-body-sm-medium text-primary">{initiative.name}</span>
        <span className="flex items-center gap-3 text-caption-sm-regular text-tertiary">
          <span>{lead?.display_name ?? t("workspace_projects.card.no_lead")}</span>
          {(initiative.start_date || initiative.target_date) && <span>{dates.join(" → ")}</span>}
          <span className="flex items-center gap-1" title={t("common.projects")}>
            <ProjectsOutline className="size-3" />
            {initiative.project_ids.length}
          </span>
          <span className="flex items-center gap-1" title={t("common.epics")}>
            <EpicOutline className="size-3" />
            {initiative.epic_ids.length}
          </span>
        </span>
      </div>
      <InitiativeProgressBar progress={initiative.progress} />
      <Badge variant={status.badge} size="sm" label={t(status.i18nKey)} />
    </Link>
  );
});
