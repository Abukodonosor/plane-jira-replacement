/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { DragHandle, DropIndicator } from "@plane/blocks/common";
import type { TPageTree } from "@plane/utils";
import { cn } from "@plane/utils";
// plane web hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePage, usePageStore } from "@/hooks/store";
import type { TPageTreeDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import { usePageTreeRowDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
// local imports
import { PageListBlock } from "./block";

const INDENT_PER_LEVEL_PX = 20;

type Props = {
  pageId: string;
  childIdsByParentId: TPageTree["childIdsByParentId"];
  depth: number;
  isLastInGroup: boolean;
  storeType: EPageStoreType;
  /** drag and drop handlers; absent when the list is not in the manual order */
  dragAndDrop?: TPageTreeDragAndDrop;
};

export const PageListTreeNode = observer(function PageListTreeNode(props: Props) {
  const { pageId, childIdsByParentId, depth, isLastInGroup, storeType, dragAndDrop } = props;
  // refs
  const rowRef = useRef<HTMLDivElement | null>(null);
  const dragHandleRef = useRef<HTMLButtonElement | null>(null);
  // states
  const [isExpanded, setIsExpanded] = useState(false);
  // store hooks
  const { filters } = usePageStore(storeType);
  const page = usePage({ pageId, storeType });
  // derived values
  const childIds = childIdsByParentId[pageId] ?? [];
  // while searching, open every branch so matching subpages are not hidden under a collapsed row
  const showChildren = isExpanded || filters.searchQuery.trim() !== "";
  // moving changes the page, so it follows the same rules as editing it (the server checks too)
  const canDrag = !!dragAndDrop && !!page?.canCurrentUserEditPage && !page.is_locked && !page.archived_at;
  const hasOpenChildren = showChildren && childIds.length > 0;

  // show where the page went when it was nested into a collapsed row
  const handleNested = useCallback(() => setIsExpanded(true), []);
  const { isDragging, instruction } = usePageTreeRowDragAndDrop({
    rowRef,
    dragHandleRef,
    pageId,
    depth,
    indentPerLevel: INDENT_PER_LEVEL_PX,
    isLastInGroup,
    hasOpenChildren,
    canDrag,
    dragAndDrop,
    onNested: handleNested,
  });

  return (
    <>
      <div
        ref={rowRef}
        className={cn("group/page-tree-row relative", {
          "opacity-50": isDragging,
          "rounded-sm outline-2 -outline-offset-2 outline-accent-strong outline-solid":
            instruction?.type === "make-child",
        })}
      >
        {dragAndDrop && (
          // outside the row's link: a link would start its own native drag instead
          <div className="absolute top-1/2 left-1 z-[3] -translate-y-1/2 opacity-0 group-hover/page-tree-row:opacity-100 focus-within:opacity-100">
            <DragHandle ref={dragHandleRef} disabled={!canDrag} />
          </div>
        )}
        <DropIndicator classNames="absolute top-0 z-[2]" isVisible={instruction?.type === "reorder-above"} />
        <PageListBlock
          pageId={pageId}
          storeType={storeType}
          depth={depth}
          subpageCount={childIds.length}
          isExpanded={showChildren}
          onToggleExpanded={() => setIsExpanded((prev) => !prev)}
        />
        <DropIndicator classNames="absolute bottom-0 z-[2]" isVisible={instruction?.type === "reorder-below"} />
      </div>
      {showChildren &&
        childIds.map((childId, index) => (
          <PageListTreeNode
            key={childId}
            pageId={childId}
            childIdsByParentId={childIdsByParentId}
            depth={depth + 1}
            isLastInGroup={index === childIds.length - 1}
            storeType={storeType}
            dragAndDrop={dragAndDrop}
          />
        ))}
    </>
  );
});
