/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useRef } from "react";
import { useRouter } from "next/navigation";
// plane imports
import { setToast } from "@plane/blocks/toast";
import type { TPage } from "@plane/types";
// hooks
import { EPageStoreType, usePageStore } from "@/hooks/store";

/** creates a page in the given project from the sidebar tree and opens it */
export const useCreateSidebarPage = (workspaceSlug: string, projectId: string) => {
  const router = useRouter();
  const { createPage } = usePageStore(EPageStoreType.PROJECT);
  // a double click must not create two pages
  const isCreating = useRef(false);

  return useCallback(
    async (pageData: Partial<TPage>) => {
      if (isCreating.current) return;
      isCreating.current = true;
      try {
        const page = await createPage(pageData, projectId);
        if (page?.id) router.push(`/${workspaceSlug}/projects/${projectId}/pages/${page.id}`);
      } catch (error) {
        const message = (error as { error?: string } | undefined)?.error;
        setToast({
          type: "error",
          title: "Error!",
          message: message || "Page could not be created. Please try again.",
        });
      } finally {
        isCreating.current = false;
      }
    },
    [createPage, router, workspaceSlug, projectId]
  );
};
