/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { InitiativeOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// components
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { InitiativeFormModal } from "@/components/initiatives";
// hooks
import { useInitiative } from "@/hooks/store/use-initiative";
import { useAppRouter } from "@/hooks/use-app-router";

export const InitiativesHeader = observer(function InitiativesHeader() {
  const { workspaceSlug, initiativeId } = useParams();
  const { t } = useTranslation();
  const router = useAppRouter();
  const { getInitiativeById, createInitiative } = useInitiative();
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const slug = workspaceSlug?.toString() ?? "";
  const initiative = initiativeId ? getInitiativeById(initiativeId.toString()) : undefined;

  return (
    <Header>
      <Header.LeftItem>
        <Breadcrumbs>
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label={t("initiative.label")}
                href={`/${slug}/initiatives`}
                icon={<InitiativeOutline className="size-4 text-tertiary" />}
              />
            }
          />
          {initiative && <Breadcrumbs.Item component={<BreadcrumbLink label={initiative.name} />} />}
        </Breadcrumbs>
      </Header.LeftItem>
      {!initiativeId && (
        <Header.RightItem>
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label={t("initiative.add")}
            onClick={() => setIsCreateOpen(true)}
          />
          <InitiativeFormModal
            isOpen={isCreateOpen}
            onClose={() => setIsCreateOpen(false)}
            onSubmit={async (payload) => {
              const created = await createInitiative(slug, payload);
              setToast({ type: "success", title: t("toast.success"), message: t("initiative.saved") });
              router.push(`/${slug}/initiatives/${created.id}`);
            }}
          />
        </Header.RightItem>
      )}
    </Header>
  );
});
