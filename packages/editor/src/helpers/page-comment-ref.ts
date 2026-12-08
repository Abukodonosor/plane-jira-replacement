/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { Editor } from "@tiptap/core";
// constants
import { CORE_EXTENSIONS } from "@/constants/extension";
// extensions
import { findPageCommentRanges, getPageCommentIds } from "@/extensions/page-comment/utils";
// types
import type { TPageCommentRefApi } from "@/types";

/**
 * The page comment part of the editor ref. Every method is a no-op on an editor without the
 * comment mark (rich text editors), so callers need not check which editor they hold.
 */
export const getPageCommentRefHelpers = (editor: Editor | null): TPageCommentRefApi => {
  const storage = () =>
    editor?.extensionManager.extensions.some((e) => e.name === CORE_EXTENSIONS.PAGE_COMMENT)
      ? editor.storage[CORE_EXTENSIONS.PAGE_COMMENT]
      : undefined;

  return {
    addPageCommentToSelection: (commentId) => {
      if (!editor || !storage()) return null;
      const { from, to, empty } = editor.state.selection;
      if (empty) return null;
      const text = editor.state.doc.textBetween(from, to, " ").trim();
      editor.commands.setPageComment(commentId);
      // the mark is refused where the schema allows no marks, e.g. code blocks
      return text && getPageCommentIds(editor.state.doc).has(commentId) ? text : null;
    },
    removePageComment: (commentId) => {
      if (!editor || !storage()) return;
      editor.commands.unsetPageComment(commentId);
    },
    getPageCommentIds: () => (editor && storage() ? [...getPageCommentIds(editor.state.doc)] : []),
    onPageCommentIdsChange: (callback) => {
      if (!editor || !storage()) return () => {};
      let previous = "";
      const handleUpdate = () => {
        const ids = [...getPageCommentIds(editor.state.doc)].toSorted();
        const signature = ids.join(",");
        if (signature === previous) return;
        previous = signature;
        callback(ids);
      };
      handleUpdate();
      editor.on("update", handleUpdate);
      return () => {
        editor.off("update", handleUpdate);
      };
    },
    setPageCommentState: ({ activeId, resolvedIds, threadIds }) => {
      const current = storage();
      if (!editor || !current) return;
      current.activeId = activeId;
      current.resolvedIds = new Set(resolvedIds);
      current.threadIds = threadIds ? new Set(threadIds) : null;
      editor.commands.refreshPageCommentDecorations();
    },
    setPageCommentHandlers: ({ onClick, onCreateFromSelection }) => {
      const current = storage();
      if (!current) return;
      current.onClick = onClick;
      current.onCreateFromSelection = onCreateFromSelection;
    },
    scrollToPageComment: (commentId) => {
      if (!editor || !storage()) return;
      const [range] = findPageCommentRanges(editor.state.doc, commentId);
      if (!range) return;
      editor.chain().setTextSelection(range).scrollIntoView().run();
    },
  };
};
