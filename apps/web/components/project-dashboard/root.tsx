/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { EmptyStateCompact } from "@plane/blocks/empty-state";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";
// local imports
import { ProjectDashboardBottlenecks } from "./bottlenecks";
import { ProjectDashboardVelocity } from "./velocity";
import { ProjectDashboardWorkload } from "./workload";

type Props = {
  workspaceSlug: string;
  projectId: string;
};

export const ProjectDashboardRoot = observer(function ProjectDashboardRoot({ workspaceSlug, projectId }: Props) {
  const { t } = useTranslation();
  const { getProjectById } = useProject();
  const { allowPermissions } = useUserPermissions();

  const project = getProjectById(projectId);
  // The dashboard endpoints are for admins and members, like the rest of project analytics.
  const canView = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);

  if (!project) return null;
  if (!canView)
    return (
      <div className="flex h-full w-full items-center justify-center">
        <EmptyStateCompact assetKey="unknown" assetClassName="size-20" title={t("project_dashboard.no_access")} />
      </div>
    );

  return (
    <div className="vertical-scrollbar scrollbar-lg h-full w-full overflow-y-auto">
      <div className="flex flex-col gap-12 px-page-x py-6">
        <div className="grid grid-cols-1 gap-12 xl:grid-cols-2">
          <ProjectDashboardVelocity
            workspaceSlug={workspaceSlug}
            projectId={projectId}
            isCycleViewEnabled={!!project.cycle_view}
            canEditProjectFeatures={isAdmin}
          />
          <ProjectDashboardWorkload workspaceSlug={workspaceSlug} projectId={projectId} />
        </div>
        <ProjectDashboardBottlenecks
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          projectIdentifier={project.identifier}
        />
      </div>
    </div>
  );
});
