/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import type { RefObject } from "react";
import { combine } from "@atlaskit/pragmatic-drag-and-drop/combine";
import { draggable, dropTargetForElements } from "@atlaskit/pragmatic-drag-and-drop/element/adapter";
import type { Instruction } from "@atlaskit/pragmatic-drag-and-drop-hitbox/tree-item";
import { attachInstruction, extractInstruction } from "@atlaskit/pragmatic-drag-and-drop-hitbox/tree-item";
// plane imports
import { setToast } from "@plane/blocks/toast";
import type { TPageTree, TPageTreeDropInstruction } from "@plane/utils";
import { getPageReorderPayload, getPageSiblingMovePayload } from "@plane/utils";
// hooks
import { EPageStoreType, usePageStore } from "@/hooks/store";

/** marks drags that started from a page tree row, so other drop targets can ignore them */
const PAGE_TREE_DRAG_TYPE = "page-tree-item";
const DROP_INSTRUCTIONS: TPageTreeDropInstruction[] = ["reorder-above", "reorder-below", "make-child"];

export type TPageTreeDragAndDrop = {
  /** whether a drop of sourceId on targetId with this instruction is allowed */
  canDrop: (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) => boolean;
  onDrop: (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) => void;
  /** whether the page can move one place up or down among its siblings (menu, not drag) */
  canMove: (pageId: string, direction: "up" | "down") => boolean;
  move: (pageId: string, direction: "up" | "down") => void;
};

/**
 * Drop rules and handling for one shown page tree (the Pages list or a project's tree in the
 * sidebar). Both write the same shared manual order through the same store action, so a move
 * in one shows at once in the other. Undefined when dragging is not offered.
 */
export const usePageTreeDragAndDrop = (args: {
  pageTree: TPageTree | undefined;
  projectId: string | undefined;
  enabled: boolean;
}): TPageTreeDragAndDrop | undefined => {
  const { pageTree, projectId, enabled } = args;
  const { data, reorderPage } = usePageStore(EPageStoreType.PROJECT);

  // real parents of the shown pages; the tree is recomputed whenever one of them changes
  const parentById = useMemo(() => {
    if (!pageTree) return {};
    const shownIds = [...pageTree.rootIds, ...Object.values(pageTree.childIdsByParentId).flat()];
    return Object.fromEntries(shownIds.map((id) => [id, data[id]?.parent ?? null]));
  }, [pageTree, data]);

  return useMemo(() => {
    if (!enabled || !pageTree || !projectId) return undefined;
    const payloadFor = (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) =>
      getPageReorderPayload({ tree: pageTree, parentById, sourceId, targetId, instruction });
    const movePayloadFor = (pageId: string, direction: "up" | "down") =>
      getPageSiblingMovePayload({ tree: pageTree, parentById, pageId, direction });
    const send = (pageId: string, payload: ReturnType<typeof payloadFor>) => {
      if (!payload) return;
      reorderPage(pageId, payload, projectId).catch((error: { error?: string } | undefined) =>
        setToast({
          type: "error",
          title: "Error!",
          message: error?.error || "Page could not be moved. Please try again.",
        })
      );
    };
    return {
      canDrop: (sourceId, targetId, instruction) => payloadFor(sourceId, targetId, instruction) !== null,
      onDrop: (sourceId, targetId, instruction) => send(sourceId, payloadFor(sourceId, targetId, instruction)),
      canMove: (pageId, direction) => movePayloadFor(pageId, direction) !== null,
      move: (pageId, direction) => send(pageId, movePayloadFor(pageId, direction)),
    };
  }, [enabled, pageTree, parentById, projectId, reorderPage]);
};

/**
 * Makes one tree row draggable (from its handle) and a drop target that reads above/below/nest
 * from the pointer position, the same way in every tree.
 */
export const usePageTreeRowDragAndDrop = (args: {
  rowRef: RefObject<HTMLElement | null>;
  dragHandleRef: RefObject<HTMLElement | null>;
  pageId: string;
  depth: number;
  indentPerLevel: number;
  isLastInGroup: boolean;
  /** with its children open below it, "below" this row means "first child" */
  hasOpenChildren: boolean;
  canDrag: boolean;
  dragAndDrop: TPageTreeDragAndDrop | undefined;
  /** called when a page is nested into this row, e.g. to open it */
  onNested?: () => void;
}): { isDragging: boolean; instruction: Instruction | null } => {
  const {
    rowRef,
    dragHandleRef,
    pageId,
    depth,
    indentPerLevel,
    isLastInGroup,
    hasOpenChildren,
    canDrag,
    dragAndDrop,
    onNested,
  } = args;
  const [isDragging, setIsDragging] = useState(false);
  const [instruction, setInstruction] = useState<Instruction | null>(null);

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
              indentPerLevel,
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
          if (dropped.type === "make-child") onNested?.();
          dragAndDrop.onDrop(String(source.data.id), pageId, dropped.type as TPageTreeDropInstruction);
        },
      })
    );
  }, [
    rowRef,
    dragHandleRef,
    canDrag,
    depth,
    dragAndDrop,
    hasOpenChildren,
    indentPerLevel,
    isLastInGroup,
    onNested,
    pageId,
  ]);

  return { isDragging, instruction };
};
