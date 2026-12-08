/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useRef, useState } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable, dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import type { Instruction } from "@atlaskit/pragmatic-drag-and-drop-hitbox/tree-item";
import { attachInstruction, extractInstruction } from "@atlaskit/pragmatic-drag-and-drop-hitbox/tree-item";
import { observer } from "mobx-react";
// plane imports
import { DragHandle, DropIndicator } from "@plane/blocks/common";
import type { TPageTree, TPageTreeDropInstruction } from "@plane/utils";
import { cn } from "@plane/utils";
// plane web hooks
import type { EPageStoreType } from "@/hooks/store";
import { usePage, usePageStore } from "@/hooks/store";
// local imports
import { PageListBlock } from "./block";

/** marks drags that started from a page tree row, so other drop targets can ignore them */
const PAGE_TREE_DRAG_TYPE = "page-tree-item";
const INDENT_PER_LEVEL_PX = 20;
const DROP_INSTRUCTIONS: TPageTreeDropInstruction[] = ["reorder-above", "reorder-below", "make-child"];

export type TPageTreeDragAndDrop = {
  /** whether a drop of sourceId on targetId with this instruction is allowed */
  canDrop: (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) => boolean;
  onDrop: (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) => void;
};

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
  const [isDragging, setIsDragging] = useState(false);
  const [instruction, setInstruction] = useState<Instruction | null>(null);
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

  useEffect(() => {
    const element = rowRef.current;
    if (!element || !dragAndDrop) return;

    return combine(
      draggable({
        element,
        dragHandle: dragHandleRef.current ?? undefined,
        canDrag: () => canDrag,
        getInitialData: () => ({ type: PAGE_TREE_DRAG_TYPE, id: pageId }),
        onDragStart: () => setIsDragging(true),
        onDrop: () => setIsDragging(false),
      }),
      dropTargetForElements({
        element,
        canDrop: ({ source }) => source.data.type === PAGE_TREE_DRAG_TYPE && source.data.id !== pageId,
        getData: ({ input, element: target, source }) =>
          attachInstruction(
            { id: pageId },
            {
              input,
              element: target,
              currentLevel: depth,
              indentPerLevel: INDENT_PER_LEVEL_PX,
              // with its children open below it, "below" this row means "first child"
              mode: hasOpenChildren ? "expanded" : isLastInGroup ? "last-in-group" : "standard",
              block: DROP_INSTRUCTIONS.filter(
                (candidate) => !dragAndDrop.canDrop(String(source.data.id), pageId, candidate)
              ),
            }
          ),
        onDrag: ({ self }) => setInstruction(extractInstruction(self.data)),
        onDragLeave: () => setInstruction(null),
        onDrop: ({ self, source }) => {
          setInstruction(null);
          const dropped = extractInstruction(self.data);
          if (!dropped || !DROP_INSTRUCTIONS.includes(dropped.type as TPageTreeDropInstruction)) return;
          // show where the page went when it was nested into a collapsed row
          if (dropped.type === "make-child") setIsExpanded(true);
          dragAndDrop.onDrop(String(source.data.id), pageId, dropped.type as TPageTreeDropInstruction);
        },
      })
    );
  }, [canDrag, depth, dragAndDrop, hasOpenChildren, isLastInGroup, pageId]);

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
