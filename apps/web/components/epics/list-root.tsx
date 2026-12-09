/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { EIssuesStoreType } from "@plane/types";
// components
import { BaseListRoot } from "@/components/issues/issue-layouts/list/base-list-root";
// hooks
import { useIssues } from "@/hooks/store/use-issues";
import { useUserPermissions } from "@/hooks/store/user";
import { IssuesStoreContext } from "@/hooks/use-issue-layout-store";
// local imports
import { EpicQuickActions } from "./quick-actions";

type Props = {
  workspaceSlug: string;
  projectId: string;
};

/**
 * The project's epics as a list. Always the list layout: epics share the project's saved display
 * filters with work items (a separate copy would need its own storage), and their layout is not
 * changed from here.
 */
export const EpicsListRoot = observer(function EpicsListRoot(props: Props) {
  const { workspaceSlug, projectId } = props;
  // store hooks
  const { issuesFilter } = useIssues(EIssuesStoreType.EPIC);
  const { allowPermissions } = useUserPermissions();

  useSWR(
    `PROJECT_EPICS_FILTERS_${workspaceSlug}_${projectId}`,
    () => issuesFilter.fetchFilters(workspaceSlug, projectId),
    { revalidateIfStale: false, revalidateOnFocus: false }
  );

  if (!issuesFilter.getIssueFilters(projectId)) return null;

  const canEditPropertiesBasedOnProject = (id: string) =>
    allowPermissions(
      [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
      EUserPermissionsLevel.PROJECT,
      workspaceSlug,
      id
    );

  return (
    <IssuesStoreContext.Provider value={EIssuesStoreType.EPIC}>
      <div className="relative h-full w-full overflow-auto bg-surface-1">
        <BaseListRoot
          QuickActions={EpicQuickActions}
          canEditPropertiesBasedOnProject={canEditPropertiesBasedOnProject}
          isEpic
        />
      </div>
    </IssuesStoreContext.Provider>
  );
});
