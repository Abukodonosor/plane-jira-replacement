/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { Outlet } from "react-router";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
// components
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { AppHeader } from "@/components/core/app-header";
import { ContentWrapper } from "@/components/core/content-wrapper";
// hooks
import { useUserPermissions } from "@/hooks/store/user";
// local
import { InitiativesHeader } from "./header";

function WorkspaceInitiativesLayout() {
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  // Guests have no access to initiatives; the API refuses them too.
  const canView = allowPermissions([EUserPermissions.ADMIN, EUserPermissions.MEMBER], EUserPermissionsLevel.WORKSPACE);

  if (workspaceUserInfo && !canView) return <NotAuthorizedView className="h-auto" />;

  return (
    <>
      <AppHeader header={<InitiativesHeader />} />
      <ContentWrapper>
        <Outlet />
      </ContentWrapper>
    </>
  );
}

export default observer(WorkspaceInitiativesLayout);
