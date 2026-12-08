/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Mark, mergeAttributes } from "@tiptap/core";
// constants
import { CORE_EXTENSIONS } from "@/constants/extension";

export const PAGE_COMMENT_ID_ATTRIBUTE = "data-comment-id";

/**
 * Schema of the inline comment mark. It ties a run of text to a page comment thread by id.
 * The mark lives in the shared document, so it moves with its text through later edits by
 * anyone; if all of the text is deleted the mark goes with it and the thread is "detached".
 *
 * - inclusive: false, so typing at either edge does not grow the commented range
 * - excludes: "", so comments may overlap (two threads on the same words)
 * - code blocks allow no marks, so code cannot be commented inline
 *
 * The live server and the HTML codecs use this schema-only version; the editor adds the
 * commands and the click/highlight behaviour on top of it.
 */
export const PageCommentMarkConfig = Mark.create({
  name: CORE_EXTENSIONS.PAGE_COMMENT,
  inclusive: false,
  excludes: "",
  spanning: true,

  addAttributes() {
    return {
      commentId: {
        default: null,
        parseHTML: (element: HTMLElement) => element.getAttribute(PAGE_COMMENT_ID_ATTRIBUTE),
        renderHTML: (attributes: { commentId: string | null }) =>
          attributes.commentId ? { [PAGE_COMMENT_ID_ATTRIBUTE]: attributes.commentId } : {},
      },
    };
  },

  parseHTML() {
    // above the default 50 so the generic span rule of the text color mark does not claim
    // these spans first (which loses the comment id when HTML is parsed, e.g. on the server)
    return [{ tag: `span[${PAGE_COMMENT_ID_ATTRIBUTE}]`, priority: 60 }];
  },

  renderHTML({ HTMLAttributes }) {
    return ["span", mergeAttributes({ class: "page-comment-mark" }, HTMLAttributes), 0];
  },
});
