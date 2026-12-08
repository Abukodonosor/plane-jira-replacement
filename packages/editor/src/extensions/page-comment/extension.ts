/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Fragment, Slice } from "@tiptap/pm/model";
import type { Node as ProseMirrorNode } from "@tiptap/pm/model";
import { Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
// constants
import { CORE_EXTENSIONS } from "@/constants/extension";
// local imports
import { PAGE_COMMENT_ID_ATTRIBUTE, PageCommentMarkConfig } from "./extension-config";
import { findPageCommentRanges } from "./utils";

export type PageCommentExtensionStorage = {
  /** the thread the user is looking at; its text is highlighted more strongly */
  activeId: string | null;
  /** resolved threads keep their mark but lose the highlight */
  resolvedIds: Set<string>;
  /**
   * threads the app knows about; when set, marks of other ids (a draft that was never posted,
   * or a thread deleted elsewhere) are not highlighted. null highlights every mark.
   */
  threadIds: Set<string> | null;
  /** called when the user clicks commented text, with every thread under the click */
  onClick: ((commentIds: string[]) => void) | null;
  /** called by the bubble menu's Comment button; set by the app when comments are available */
  onCreateFromSelection: (() => void) | null;
};

declare module "@tiptap/core" {
  interface Commands<ReturnType> {
    [CORE_EXTENSIONS.PAGE_COMMENT]: {
      /** anchor a comment thread to the current selection */
      setPageComment: (commentId: string) => ReturnType;
      /** remove a thread's anchor wherever it is in the document */
      unsetPageComment: (commentId: string) => ReturnType;
      /** re-render the highlights after activeId or resolvedIds changed */
      refreshPageCommentDecorations: () => ReturnType;
    };
  }
  interface Storage {
    [CORE_EXTENSIONS.PAGE_COMMENT]: PageCommentExtensionStorage;
  }
}

const pageCommentPluginKey = new PluginKey<DecorationSet>("pageCommentHighlights");
const REFRESH_META = "refreshPageCommentDecorations";

export const PageCommentExtension = PageCommentMarkConfig.extend<unknown, PageCommentExtensionStorage>({
  addStorage() {
    return {
      activeId: null,
      resolvedIds: new Set<string>(),
      threadIds: null,
      onClick: null,
      onCreateFromSelection: null,
    };
  },

  addCommands() {
    return {
      setPageComment:
        (commentId) =>
        ({ state, tr, dispatch }) => {
          const { from, to, empty } = state.selection;
          if (empty) return false;
          if (dispatch) tr.addMark(from, to, state.schema.marks[this.name].create({ commentId }));
          return true;
        },
      unsetPageComment:
        (commentId) =>
        ({ state, tr, dispatch }) => {
          const ranges = findPageCommentRanges(state.doc, commentId);
          if (ranges.length === 0) return false;
          if (dispatch) {
            const mark = state.schema.marks[this.name].create({ commentId });
            ranges.forEach(({ from, to }) => tr.removeMark(from, to, mark));
          }
          return true;
        },
      refreshPageCommentDecorations:
        () =>
        ({ tr, dispatch }) => {
          if (dispatch) tr.setMeta(REFRESH_META, true);
          return true;
        },
    };
  },

  addProseMirrorPlugins() {
    const storage = this.storage;
    const markName = this.name;

    const buildDecorations = (doc: Parameters<typeof findPageCommentRanges>[0]) => {
      const decorations: Decoration[] = [];
      doc.descendants((node, pos) => {
        if (!node.isText) return;
        const ids = node.marks
          .filter((mark) => mark.type.name === markName && mark.attrs.commentId)
          .map((mark) => mark.attrs.commentId as string)
          .filter((id) => !storage.threadIds || storage.threadIds.has(id));
        if (ids.length === 0) return;
        const open = ids.filter((id) => !storage.resolvedIds.has(id));
        // the thread being looked at is highlighted even when resolved, so it can be found
        const className =
          storage.activeId && ids.includes(storage.activeId)
            ? "page-comment-mark--active"
            : open.length === 0
              ? "page-comment-mark--resolved"
              : "page-comment-mark--open";
        decorations.push(Decoration.inline(pos, pos + node.nodeSize, { class: className }));
      });
      return DecorationSet.create(doc, decorations);
    };

    return [
      new Plugin<DecorationSet>({
        key: pageCommentPluginKey,
        state: {
          init: (_, state) => buildDecorations(state.doc),
          apply: (tr, previous, _oldState, newState) =>
            tr.docChanged || tr.getMeta(REFRESH_META) ? buildDecorations(newState.doc) : previous,
        },
        props: {
          decorations: (state) => pageCommentPluginKey.getState(state),
          // copied text must not take its comment along: the thread would end up anchored twice
          transformPasted: (slice) => {
            const strip = (fragment: Fragment): Fragment => {
              const children: ProseMirrorNode[] = [];
              fragment.forEach((node) => {
                const marks = node.marks.filter((mark) => mark.type.name !== markName);
                children.push(node.isText ? node.mark(marks) : node.copy(strip(node.content)).mark(marks));
              });
              return Fragment.fromArray(children);
            };
            return new Slice(strip(slice.content), slice.openStart, slice.openEnd);
          },
          handleClick: (view, pos, event) => {
            if (!storage.onClick) return false;
            const target = event.target instanceof HTMLElement ? event.target : null;
            if (!target?.closest(`span[${PAGE_COMMENT_ID_ATTRIBUTE}]`)) return false;
            const $pos = view.state.doc.resolve(pos);
            const marks = [...($pos.nodeAfter?.marks ?? []), ...($pos.nodeBefore?.marks ?? [])];
            const ids = [
              ...new Set(
                marks
                  .filter((mark) => mark.type.name === markName && mark.attrs.commentId)
                  .map((mark) => mark.attrs.commentId as string)
                  .filter((id) => !storage.threadIds || storage.threadIds.has(id))
              ),
            ];
            if (ids.length === 0) return false;
            storage.onClick(ids);
            // let the click also place the cursor as usual
            return false;
          },
        },
      }),
    ];
  },
});
