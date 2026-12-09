/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useTranslation } from "@plane/i18n";
// components
import { PageHead } from "@/components/core/page-title";
import { InitiativesListRoot } from "@/components/initiatives";
// local
import type { Route } from "./+types/page";

export default function WorkspaceInitiativesPage({ params }: Route.ComponentProps) {
  const { t } = useTranslation();

  return (
    <>
      <PageHead title={t("initiative.label")} />
      <div className="relative h-full w-full overflow-hidden overflow-y-auto">
        <InitiativesListRoot workspaceSlug={params.workspaceSlug} />
      </div>
    </>
  );
}
