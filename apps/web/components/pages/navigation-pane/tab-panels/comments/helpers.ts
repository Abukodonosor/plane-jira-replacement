/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TPageCommentMentionToken } from "@plane/utils";
import { PAGE_COMMENT_MENTION_ATTRIBUTE } from "@plane/utils";

export type TCommentSegment = { key: string; text: string; mentionUserId?: string };

const paragraphsOf = (commentHtml: string): Element[] => {
  if (!commentHtml) return [];
  const doc = new DOMParser().parseFromString(commentHtml, "text/html");
  const paragraphs = Array.from(doc.body.querySelectorAll("p"));
  return paragraphs.length > 0 ? paragraphs : [doc.body];
};

/**
 * The paragraphs of a comment as plain text. Comments are written as plain text (plus
 * mentions), so rendering text rather than HTML keeps the panel free of markup.
 */
export const getCommentParagraphs = (commentHtml: string): string[] =>
  paragraphsOf(commentHtml)
    .map((paragraph) => paragraph.textContent ?? "")
    .filter((text) => text.trim().length > 0);

/** The paragraphs split into text and @mentions, with keys for rendering. */
export const getCommentSegments = (commentHtml: string): { key: string; segments: TCommentSegment[] }[] =>
  paragraphsOf(commentHtml)
    .filter((paragraph) => (paragraph.textContent ?? "").trim().length > 0)
    .map((paragraph, position) => ({
      key: `${position}:${paragraph.textContent ?? ""}`,
      segments: Array.from(paragraph.childNodes).map((node, index) => {
        const mentionUserId =
          node instanceof Element ? (node.getAttribute(PAGE_COMMENT_MENTION_ATTRIBUTE) ?? undefined) : undefined;
        return { key: String(index), text: node.textContent ?? "", mentionUserId };
      }),
    }));

/** The mentions in a comment, as the composer tracks them, so editing keeps them. */
export const getCommentMentionTokens = (commentHtml: string): TPageCommentMentionToken[] => {
  if (!commentHtml) return [];
  const doc = new DOMParser().parseFromString(commentHtml, "text/html");
  return Array.from(doc.body.querySelectorAll(`[${PAGE_COMMENT_MENTION_ATTRIBUTE}]`)).map((element) => ({
    userId: element.getAttribute(PAGE_COMMENT_MENTION_ATTRIBUTE) ?? "",
    label: element.textContent ?? "",
  }));
};
