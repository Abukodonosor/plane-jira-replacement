/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { ConfirmDialog } from "@plane/blocks/dialog";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import { getPageName } from "@plane/utils";
// hooks
import { EPageStoreType, usePageStore } from "@/hooks/store";
import { useAppRouter } from "@/hooks/use-app-router";
// store
import type { TPageInstance } from "@/store/pages/base-page";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  page: TPageInstance;
  workspaceSlug: string;
  projectId: string;
  /** the page open on screen, if it is in this project */
  activePageId: string | undefined;
};

/**
 * Deletes a page from the sidebar tree in one confirmed step. The server only deletes archived
 * pages, so an active page is archived first. Archiving takes the subpages along, and deleting
 * removes only this page: its subpages stay in the archive, which the dialog says.
 */
export const SidebarDeletePageDialog = observer(function SidebarDeletePageDialog(props: Props) {
  const { isOpen, onClose, page, workspaceSlug, projectId, activePageId } = props;
  const { t } = useTranslation();
  const router = useAppRouter();
  const [isDeleting, setIsDeleting] = useState(false);
  const { removePage, getPageDescendantIds } = usePageStore(EPageStoreType.PROJECT);

  if (!page.id) return null;
  const pageId = page.id;
  const pageName = getPageName(page.name);
  // only pages loaded here are counted; the server also archives subpages this user cannot see
  const subpageCount = getPageDescendantIds(pageId).size;
  const isArchived = !!page.archived_at;

  const handleDelete = async () => {
    setIsDeleting(true);
    try {
      if (!page.archived_at) {
        await page.archive({});
        // archive() reports a refusal by putting archived_at back instead of throwing
        if (!page.archived_at) {
          setToast({ type: "error", title: t("error"), message: t("sidebar.page_tree.delete.archive_failed") });
          return;
        }
      }
      try {
        await removePage({ pageId, projectId });
      } catch (error) {
        setToast({
          type: "error",
          title: t("error"),
          message: (error as { error?: string } | undefined)?.error || t("sidebar.page_tree.delete.delete_failed"),
        });
        return;
      }
      onClose();
      setToast({
        type: "success",
        title: t("success"),
        message: t("sidebar.page_tree.delete.done", { page: pageName }),
      });
      if (activePageId === pageId) router.push(`/${workspaceSlug}/projects/${projectId}/pages`);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <ConfirmDialog
      isOpen={isOpen}
      handleClose={onClose}
      handleSubmit={handleDelete}
      isSubmitting={isDeleting}
      title={t("sidebar.page_tree.delete.title")}
      content={
        <div className="flex flex-col gap-2">
          <p>
            {t(isArchived ? "sidebar.page_tree.delete.body_archived" : "sidebar.page_tree.delete.body", {
              page: pageName,
            })}
          </p>
          {subpageCount > 0 && (
            <p className="font-medium text-primary">
              {t("sidebar.page_tree.delete.subpages", { count: subpageCount })}
            </p>
          )}
        </div>
      }
    />
  );
});
