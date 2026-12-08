/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { sortBy } from "lodash-es";
import type { TPageComment } from "@plane/types";

export type TPageCommentThread = {
  root: TPageComment;
  replies: TPageComment[];
  isResolved: boolean;
  /** an inline thread whose text is no longer in the page */
  isDetached: boolean;
};

export type TPageCommentThreadFilter = "open" | "resolved" | "all";

/**
 * @description groups a page's comments into threads, oldest first, replies oldest first.
 * A reply whose thread is missing (deleted meanwhile) is dropped rather than shown on its own.
 * @param {TPageComment[]} comments
 * @param {Set<string> | undefined} anchoredIds comment mark ids present in the document; when
 * given, an inline thread whose id is not in it is reported as detached
 */
export const groupPageCommentThreads = (comments: TPageComment[], anchoredIds?: Set<string>): TPageCommentThread[] => {
  const repliesByRootId = new Map<string, TPageComment[]>();
  comments.forEach((comment) => {
    if (!comment.parent) return;
    const replies = repliesByRootId.get(comment.parent) ?? [];
    replies.push(comment);
    repliesByRootId.set(comment.parent, replies);
  });

  const roots = sortBy(
    comments.filter((comment) => !comment.parent),
    (comment) => comment.created_at
  );
  return roots.map((root) => ({
    root,
    replies: sortBy(repliesByRootId.get(root.id) ?? [], (comment) => comment.created_at),
    isResolved: !!root.resolved_at,
    isDetached: !!root.anchor_id && !!anchoredIds && !anchoredIds.has(root.anchor_id),
  }));
};

/**
 * @description keeps the threads matching the open/resolved filter
 */
export const filterPageCommentThreads = (threads: TPageCommentThread[], filter: TPageCommentThreadFilter) =>
  filter === "all" ? threads : threads.filter((thread) => thread.isResolved === (filter === "resolved"));

const HTML_ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/**
 * @description turns what was typed into a comment into its HTML: one escaped paragraph per
 * line, blank lines dropped
 * @param {string} text
 * @returns {string}
 */
export const plainTextToCommentHtml = (text: string): string =>
  text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => `<p>${line.replace(/[&<>"']/g, (char) => HTML_ESCAPES[char])}</p>`)
    .join("");
