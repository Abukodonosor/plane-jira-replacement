/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { EmptyStateDetailed } from "@plane/blocks/empty-state";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// hooks
import { useInitiative } from "@/hooks/store/use-initiative";
// local
import { InitiativeFormModal } from "./form-modal";
import { InitiativeListItem } from "./list-item";

type Props = {
  workspaceSlug: string;
};

export const InitiativesListRoot = observer(function InitiativesListRoot({ workspaceSlug }: Props) {
  const { t } = useTranslation();
  const { getWorkspaceInitiatives, fetchInitiatives, createInitiative } = useInitiative();
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const { error } = useSWR(`INITIATIVES_${workspaceSlug}`, () => fetchInitiatives(workspaceSlug));
  const initiatives = getWorkspaceInitiatives(workspaceSlug);

  if (error && !initiatives)
    return (
      <div className="grid size-full place-items-center">
        <EmptyStateDetailed assetKey="initiative" title={t("initiative.error_load")} />
      </div>
    );
  if (!initiatives) return null;

  return (
    <>
      {initiatives.length === 0 ? (
        <div className="grid size-full place-items-center px-2">
          <EmptyStateDetailed
            assetKey="initiative"
            title={t("initiative.empty_state.title")}
            description={t("initiative.empty_state.description")}
            actions={[{ label: t("initiative.add"), variant: "primary", onClick: () => setIsCreateOpen(true) }]}
          />
        </div>
      ) : (
        <div className="flex flex-col">
          {initiatives.map((initiative) => (
            <InitiativeListItem key={initiative.id} workspaceSlug={workspaceSlug} initiative={initiative} />
          ))}
        </div>
      )}
      <InitiativeFormModal
        isOpen={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        onSubmit={async (payload) => {
          await createInitiative(workspaceSlug, payload);
          setToast({ type: "success", title: t("toast.success"), message: t("initiative.saved") });
        }}
      />
    </>
  );
});
