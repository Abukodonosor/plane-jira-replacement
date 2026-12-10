/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useTranslation } from "@plane/i18n";
// components
import { PageHead } from "@/components/core/page-title";
import { InitiativeDetailRoot } from "@/components/initiatives";
// hooks
import { useInitiative } from "@/hooks/store/use-initiative";
// local
import type { Route } from "./+types/page";

function WorkspaceInitiativeDetailPage({ params }: Route.ComponentProps) {
  const { workspaceSlug, initiativeId } = params;
  const { t } = useTranslation();
  const { getInitiativeById } = useInitiative();

  return (
    <>
      <PageHead title={getInitiativeById(initiativeId)?.name ?? t("initiative.label")} />
      <div className="relative h-full w-full overflow-hidden overflow-y-auto">
        <InitiativeDetailRoot workspaceSlug={workspaceSlug} initiativeId={initiativeId} />
      </div>
    </>
  );
}

export default observer(WorkspaceInitiativeDetailPage);
