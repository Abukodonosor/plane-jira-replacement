/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect } from "react";
import { reaction } from "mobx";
import { observer } from "mobx-react";
import { useRouter } from "next/navigation";
import { v4 as uuidv4 } from "uuid";
// plane imports
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// components
import { PAGE_NAVIGATION_PANE_TABS_QUERY_PARAM } from "@/components/pages/navigation-pane";
// hooks
import { usePageComments } from "@/hooks/store";
import { useQueryParams } from "@/hooks/use-query-params";
// store
import type { TPageInstance } from "@/store/pages/base-page";

type Props = {
  page: TPageInstance;
};

/**
 * Connects the page editor with the page's comment threads for as long as the page is open,
 * whether or not the comments pane is: clicking commented text opens its thread, the bubble
 * menu's Comment button starts an inline thread, the editor shows which threads are active
 * or resolved, and the store learns which anchors are still in the document.
 */
export const PageInlineCommentsBridge = observer(function PageInlineCommentsBridge(props: Props) {
  const { page } = props;
  const pageId = page.id;
  const editorRef = page.editor.editorRef;
  const canWrite = page.isContentEditable;
  const { t } = useTranslation();
  const store = usePageComments();
  const router = useRouter();
  const { updateQueryParams } = useQueryParams();

  const openCommentsPane = useCallback(() => {
    router.push(updateQueryParams({ paramsToAdd: { [PAGE_NAVIGATION_PANE_TABS_QUERY_PARAM]: "comments" } }));
  }, [router, updateQueryParams]);

  // load the threads with the page, so highlights know their state before the pane opens
  useEffect(() => {
    if (!pageId) return;
    store
      .fetchComments(pageId)
      .catch(() =>
        setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") })
      );
  }, [pageId, store, t]);

  // which anchors are in the document: threads whose text was deleted show as detached
  useEffect(() => {
    if (!pageId || !editorRef) return;
    return editorRef.onPageCommentIdsChange((ids) => store.setAnchoredIds(pageId, ids));
  }, [pageId, editorRef, store]);

  // clicks on commented text, and the Comment button for new inline threads
  useEffect(() => {
    if (!pageId || !editorRef) return;
    editorRef.setPageCommentHandlers({
      onClick: (anchorIds) => {
        const threadId = anchorIds.map((id) => store.getThreadIdByAnchorId(pageId, id)).find(Boolean);
        if (!threadId) return;
        const thread = store.getThreads(pageId).find((candidate) => candidate.root.id === threadId);
        // make sure the thread is listed under the current filter
        if (thread && store.filter !== "all" && thread.isResolved !== (store.filter === "resolved"))
          store.setFilter("all");
        store.setActiveThread(pageId, threadId);
        openCommentsPane();
      },
      onCreateFromSelection: canWrite
        ? () => {
            const previousDraft = store.draftAnchorByPageId[pageId];
            if (previousDraft) editorRef.removePageComment(previousDraft.anchorId);
            const anchorId = uuidv4();
            const text = editorRef.addPageCommentToSelection(anchorId);
            if (!text) {
              store.setDraftAnchor(pageId, null);
              return;
            }
            store.setDraftAnchor(pageId, { anchorId, text });
            openCommentsPane();
          }
        : null,
    });
    return () => editorRef.setPageCommentHandlers({ onClick: null, onCreateFromSelection: null });
  }, [pageId, editorRef, canWrite, store, openCommentsPane]);

  // active, resolved and known threads drive the highlights in the page
  useEffect(() => {
    if (!pageId || !editorRef) return;
    return reaction(
      () => {
        const threads = store.getThreads(pageId);
        const activeId = store.activeThreadIdByPageId[pageId] ?? null;
        const draft = store.draftAnchorByPageId[pageId];
        const anchorOf = (threadId: string | null) =>
          threads.find((thread) => thread.root.id === threadId)?.root.anchor_id ?? null;
        return {
          activeId: draft?.anchorId ?? anchorOf(activeId),
          resolvedIds: threads
            .filter((thread) => thread.isResolved && thread.root.anchor_id)
            .map((thread) => thread.root.anchor_id as string),
          threadIds: [
            ...threads.filter((thread) => thread.root.anchor_id).map((thread) => thread.root.anchor_id as string),
            ...(draft ? [draft.anchorId] : []),
          ],
        };
      },
      (state) => editorRef.setPageCommentState(state),
      { fireImmediately: true, equals: (a, b) => JSON.stringify(a) === JSON.stringify(b) }
    );
  }, [pageId, editorRef, store]);

  // an unposted draft must not outlive the page view, or its mark would stay in the document
  useEffect(
    () => () => {
      if (!pageId || !editorRef) return;
      const draft = store.draftAnchorByPageId[pageId];
      if (draft) {
        editorRef.removePageComment(draft.anchorId);
        store.setDraftAnchor(pageId, null);
      }
    },
    [pageId, editorRef, store]
  );

  return null;
});
