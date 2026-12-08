/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/**
 * The paragraphs of a comment as plain text. Comments are written as plain text, so this
 * is all there is to show, and rendering text (not HTML) keeps the panel free of markup.
 */
export const getCommentParagraphs = (commentHtml: string): string[] => {
  if (!commentHtml) return [];
  const doc = new DOMParser().parseFromString(commentHtml, "text/html");
  const paragraphs = Array.from(doc.body.querySelectorAll("p"))
    .map((paragraph) => paragraph.textContent ?? "")
    .filter((text) => text.trim().length > 0);
  return paragraphs.length > 0 ? paragraphs : [doc.body.textContent ?? ""];
};

/** The paragraphs with keys for rendering; a comment's paragraphs never reorder. */
export const getKeyedCommentParagraphs = (commentHtml: string): { key: string; text: string }[] =>
  getCommentParagraphs(commentHtml).map((text, position) => ({ key: `${position}:${text}`, text }));
