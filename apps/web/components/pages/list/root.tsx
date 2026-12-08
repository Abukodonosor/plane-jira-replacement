/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
// plane imports
import { setToast } from "@plane/blocks/toast";
import type { TPageNavigationTabs } from "@plane/types";
import type { TPageTreeDropInstruction } from "@plane/utils";
import { getPageReorderPayload } from "@plane/utils";
// components
import { ListLayout } from "@/components/core/list";
// plane web hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePageStore } from "@/hooks/store";
// local imports
import type { TPageTreeDragAndDrop } from "./tree-node";
import { PageListTreeNode } from "./tree-node";

type TPagesListRoot = {
  pageType: TPageNavigationTabs;
  storeType: EPageStoreType;
};

export const PagesListRoot = observer(function PagesListRoot(props: TPagesListRoot) {
  const { pageType, storeType } = props;
  // store hooks
  const { data, filters, canCurrentUserCreatePage, getCurrentProjectFilteredPageTreeByTab, reorderPage } =
    usePageStore(storeType);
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

  // real parents of the shown pages; the tree is recomputed whenever one of them changes
  const parentById = useMemo(() => {
    if (!pageTree) return {};
    const shownIds = [...pageTree.rootIds, ...Object.values(pageTree.childIdsByParentId).flat()];
    return Object.fromEntries(shownIds.map((id) => [id, data[id]?.parent ?? null]));
  }, [pageTree, data]);

  const dragAndDrop = useMemo<TPageTreeDragAndDrop | undefined>(() => {
    if (!isDragAndDropEnabled || !pageTree) return undefined;
    const payloadFor = (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) =>
      getPageReorderPayload({ tree: pageTree, parentById, sourceId, targetId, instruction });
    return {
      canDrop: (sourceId, targetId, instruction) => payloadFor(sourceId, targetId, instruction) !== null,
      onDrop: (sourceId, targetId, instruction) => {
        const payload = payloadFor(sourceId, targetId, instruction);
        if (!payload) return;
        reorderPage(sourceId, payload).catch((error: { error?: string } | undefined) =>
          setToast({
            type: "error",
            title: "Error!",
            message: error?.error || "Page could not be moved. Please try again.",
          })
        );
      },
    };
  }, [isDragAndDropEnabled, pageTree, parentById, reorderPage]);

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
