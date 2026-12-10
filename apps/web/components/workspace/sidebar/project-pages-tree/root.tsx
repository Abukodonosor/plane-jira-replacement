/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { observer } from "mobx-react";
import { usePathname } from "next/navigation";
// plane imports
import { EPageAccess, EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { TextButton } from "@makeplane/propel/components/text-button";
import { AddOutline } from "@makeplane/propel/icons";
// hooks
import { useCreateSidebarPage } from "@/hooks/pages/use-create-sidebar-page";
import { usePageTreeDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import type { TSidebarPageTreeExpansion } from "@/hooks/pages/use-sidebar-page-tree-expansion";
import { EPageStoreType, usePageStore } from "@/hooks/store";
import { useUserPermissions } from "@/hooks/store/user";
// local imports
import { SidebarDeletePageDialog } from "./delete-page-dialog";
import { SidebarPageTreeNode } from "./node";

type Props = {
  workspaceSlug: string;
  projectId: string;
  expansion: TSidebarPageTreeExpansion;
  onNavigate: () => void;
};

/**
 * A project's pages and subpages under its Pages item in the sidebar: the same store and the
 * same shared manual order as the Pages list, loaded when the item is first opened.
 */
export const SidebarProjectPagesTree = observer(function SidebarProjectPagesTree(props: Props) {
  const { workspaceSlug, projectId, expansion, onNavigate } = props;
  const { t } = useTranslation();
  // the sidebar is rendered above the page route, so its params are not visible here
  const pathname = usePathname();
  const [, routeProjectId, routePageId] = pathname.match(/\/projects\/([^/]+)\/pages\/([^/]+)/) ?? [];
  const containerRef = useRef<HTMLDivElement | null>(null);
  // store hooks
  const { data, getProjectPageTree, sidebarTreeStateByProjectId, fetchProjectPagesForSidebar } = usePageStore(
    EPageStoreType.PROJECT
  );
  const { allowPermissions } = useUserPermissions();
  const createPage = useCreateSidebarPage(workspaceSlug, projectId);
  // the delete dialog lives here, not in the row: archiving hides the row before the delete ends
  const [pageIdToDelete, setPageIdToDelete] = useState<string | null>(null);
  // derived values
  const loadState = sidebarTreeStateByProjectId[projectId];
  const pageTree = getProjectPageTree(projectId);
  const activePageId = routeProjectId === projectId ? routePageId : undefined;
  // the server checks every move; the handle is only offered to people who could make one
  const canArrange = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );
  const dragAndDrop = usePageTreeDragAndDrop({ pageTree, projectId, enabled: canArrange });

  // lazy: load when first shown, not with the sidebar
  useEffect(() => {
    if (loadState === undefined) fetchProjectPagesForSidebar(workspaceSlug, projectId).catch(() => undefined);
  }, [loadState, fetchProjectPagesForSidebar, workspaceSlug, projectId]);

  // open the branches down to the page being viewed, then bring it into view once
  const { expandAll } = expansion;
  useEffect(() => {
    if (!activePageId || loadState !== "loaded") return;
    const ancestors: string[] = [];
    for (let id = data[activePageId]?.parent; id && ancestors.length < 1000; id = data[id]?.parent) ancestors.push(id);
    expandAll(ancestors);
    // pageTree changes whenever a shown page's parent does; data itself keeps its identity
  }, [activePageId, loadState, data, pageTree, expandAll]);
  useEffect(() => {
    if (!activePageId || loadState !== "loaded") return;
    const row = containerRef.current?.querySelector(`[data-sidebar-page-id="${activePageId}"]`);
    row?.scrollIntoView({ block: "nearest" });
  }, [activePageId, loadState]);

  if (loadState === "error")
    return (
      <div className="flex items-center gap-2 py-1 pl-7 text-caption-sm-regular text-tertiary">
        <span>{t("something_went_wrong")}</span>
        <TextButton
          size="md"
          variant="secondary"
          label={t("common.retry")}
          onClick={() => fetchProjectPagesForSidebar(workspaceSlug, projectId).catch(() => undefined)}
        />
      </div>
    );
  if (loadState !== "loaded" && pageTree.rootIds.length === 0)
    return <div aria-busy className="ml-7 h-6 w-24 animate-pulse rounded-sm bg-layer-1" />;
  const addPageButton = canArrange && (
    <div className="py-1 pl-4">
      <TextButton
        size="md"
        variant="secondary"
        icon={<AddOutline className="size-3.5" />}
        label={t("sidebar.page_tree.add_page")}
        onClick={() => createPage({ access: EPageAccess.PUBLIC })}
      />
    </div>
  );
  const pageToDelete = pageIdToDelete ? data[pageIdToDelete] : undefined;
  // closes by itself once the page is gone from the store
  const deleteDialog = pageToDelete && (
    <SidebarDeletePageDialog
      isOpen
      onClose={() => setPageIdToDelete(null)}
      page={pageToDelete}
      workspaceSlug={workspaceSlug}
      projectId={projectId}
      activePageId={activePageId}
    />
  );
  if (pageTree.rootIds.length === 0)
    return (
      <>
        <p className="py-1 pl-7 text-caption-sm-regular text-tertiary">{t("wiki_collections.list.no_pages_title")}</p>
        {addPageButton}
        {deleteDialog}
      </>
    );

  return (
    <div ref={containerRef} className="flex flex-col gap-px pl-3">
      {pageTree.rootIds.map((pageId, index) => (
        <SidebarPageTreeNode
          key={pageId}
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          pageId={pageId}
          childIdsByParentId={pageTree.childIdsByParentId}
          depth={0}
          isLastInGroup={index === pageTree.rootIds.length - 1}
          activePageId={activePageId}
          expansion={expansion}
          dragAndDrop={dragAndDrop}
          onNavigate={onNavigate}
          onDeletePage={setPageIdToDelete}
        />
      ))}
      {addPageButton}
      {deleteDialog}
    </div>
  );
});
