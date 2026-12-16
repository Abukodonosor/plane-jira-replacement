/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// components
import { MoveToModal } from "@/components/move/move-to-modal";
// hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePageStore } from "@/hooks/store";
import { useAppRouter } from "@/hooks/use-app-router";
// store
import type { TPageInstance } from "@/store/pages/base-page";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  page: TPageInstance;
  storeType: EPageStoreType;
};

/** "Move to…" for a project page: the page and its child pages go to another project. */
export const MovePageModal = observer(function MovePageModal(props: Props) {
  const { isOpen, onClose, page, storeType } = props;
  const { workspaceSlug, pageId } = useParams();
  const router = useAppRouter();
  const { forgetMovedPages } = usePageStore(storeType);
  const projectId = page.project_ids?.[0];

  if (!page.id || !projectId || !workspaceSlug) return null;

  return (
    <MoveToModal
      kind="page"
      isOpen={isOpen}
      onClose={onClose}
      workspaceSlug={workspaceSlug.toString()}
      projectId={projectId}
      entityId={page.id}
      allowOtherWorkspaces
      onMoved={(result) => {
        forgetMovedPages(result.moved);
        // Viewing the page (or one of its children) now: follow it to its new project.
        if (pageId && result.moved.includes(pageId.toString())) {
          router.push(`/${result.workspace_slug}/projects/${result.project_id}/pages/${pageId.toString()}/`);
        }
      }}
    />
  );
});
