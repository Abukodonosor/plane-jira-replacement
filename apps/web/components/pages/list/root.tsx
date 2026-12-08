/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import type { TPageNavigationTabs } from "@plane/types";
// components
import { ListLayout } from "@/components/core/list";
// plane web hooks
import { usePageTreeDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import type { EPageStoreType } from "@/hooks/store";
import { usePageStore } from "@/hooks/store";
// local imports
import { PageListTreeNode } from "./tree-node";

type TPagesListRoot = {
  pageType: TPageNavigationTabs;
  storeType: EPageStoreType;
};

export const PagesListRoot = observer(function PagesListRoot(props: TPagesListRoot) {
  const { pageType, storeType } = props;
  // store hooks
  const { filters, canCurrentUserCreatePage, getCurrentProjectFilteredPageTreeByTab } = usePageStore(storeType);
  const { projectId } = useParams();
  // derived values
  const pageTree = getCurrentProjectFilteredPageTreeByTab(pageType);
  const hasActiveFilters = Object.values(filters.filters ?? {}).some((value) =>
    Array.isArray(value) ? value.length > 0 : !!value
  );
  // A drop means a position in the shared order, which only makes sense when the whole tree
  // is shown in that order: manual sort, nothing filtered out, and not the archive.
  const isDragAndDropEnabled =
    canCurrentUserCreatePage &&
    filters.sortKey === "manual" &&
    filters.searchQuery.trim() === "" &&
    !hasActiveFilters &&
    pageType !== "archived";

  const dragAndDrop = usePageTreeDragAndDrop({
    pageTree,
    projectId: projectId?.toString(),
    enabled: isDragAndDropEnabled,
  });

  if (!pageTree) return <></>;
  return (
    <ListLayout>
      {pageTree.rootIds.map((pageId, index) => (
        <PageListTreeNode
          key={pageId}
          pageId={pageId}
          childIdsByParentId={pageTree.childIdsByParentId}
          depth={0}
          isLastInGroup={index === pageTree.rootIds.length - 1}
          storeType={storeType}
          dragAndDrop={dragAndDrop}
        />
      ))}
    </ListLayout>
  );
});
