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
const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);
const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** someone picked in the mention list, and the text that was inserted for them (e.g. "@dana") */
export type TPageCommentMentionToken = { userId: string; label: string };

/** the attribute that marks an @mention in comment HTML; the server reads mentions from it */
export const PAGE_COMMENT_MENTION_ATTRIBUTE = "data-mention-user-id";

/**
 * @description turns what was typed into a comment into its HTML: one escaped paragraph per
 * line, blank lines dropped, and each label inserted from the mention list wrapped as a
 * mention. Text that merely looks like a mention stays text: only picked people count.
 * @param {string} text
 * @param {TPageCommentMentionToken[]} mentions
 * @returns {string}
 */
export const plainTextToCommentHtml = (text: string, mentions: TPageCommentMentionToken[] = []): string => {
  const byLabel = new Map(mentions.map((mention) => [mention.label, mention.userId]));
  // longest first, so "@dana smith" wins over "@dana"
  const labels = sortBy([...byLabel.keys()], (label) => -label.length);
  const pattern = labels.length > 0 ? new RegExp(`(${labels.map(escapeRegExp).join("|")})`, "g") : null;

  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => {
      const parts = pattern ? line.split(pattern) : [line];
      const html = parts
        .map((part) => {
          const userId = byLabel.get(part);
          return userId
            ? `<span ${PAGE_COMMENT_MENTION_ATTRIBUTE}="${escapeHtml(userId)}">${escapeHtml(part)}</span>`
            : escapeHtml(part);
        })
        .join("");
      return `<p>${html}</p>`;
    })
    .join("");
};

/**
 * @description the @mention being typed just before the caret, if any: an "@" at the start of a
 * word followed by up to 30 non-space characters
 * @param {string} text
 * @param {number} caret
 * @returns {{ start: number; query: string } | null} where the "@" is and what follows it
 */
export const getMentionQuery = (text: string, caret: number): { start: number; query: string } | null => {
  const match = /(^|\s)@([^\s@]{0,30})$/.exec(text.slice(0, caret));
  if (!match) return null;
  return { start: caret - match[2].length - 1, query: match[2] };
};
