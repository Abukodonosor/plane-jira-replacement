/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { Node as ProseMirrorNode } from "@tiptap/pm/model";
// constants
import { CORE_EXTENSIONS } from "@/constants/extension";

export type TPageCommentRange = { from: number; to: number };

const commentIdsOfNode = (node: ProseMirrorNode): string[] =>
  node.marks
    .filter((mark) => mark.type.name === CORE_EXTENSIONS.PAGE_COMMENT && typeof mark.attrs.commentId === "string")
    .map((mark) => mark.attrs.commentId as string);

/**
 * @description ids of every comment thread still anchored somewhere in the document
 */
export const getPageCommentIds = (doc: ProseMirrorNode): Set<string> => {
  const ids = new Set<string>();
  doc.descendants((node) => {
    if (node.isText) commentIdsOfNode(node).forEach((id) => ids.add(id));
  });
  return ids;
};

/**
 * @description the text ranges carrying one comment, adjacent pieces merged
 */
export const findPageCommentRanges = (doc: ProseMirrorNode, commentId: string): TPageCommentRange[] => {
  const ranges: TPageCommentRange[] = [];
  doc.descendants((node, pos) => {
    if (!node.isText || !commentIdsOfNode(node).includes(commentId)) return;
    const last = ranges[ranges.length - 1];
    if (last && last.to === pos) last.to = pos + node.nodeSize;
    else ranges.push({ from: pos, to: pos + node.nodeSize });
  });
  return ranges;
};
