/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { ScrollArea } from "@makeplane/propel/components/scroll-area";
import { Tab, Tabs, TabsList } from "@makeplane/propel/components/tabs";
import { setToast } from "@plane/blocks/toast";
import type { TPageCommentThreadFilter } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
import { useUser } from "@/hooks/store/user";
// store
import type { TPageInstance } from "@/store/pages/base-page";
// local imports
import { PageCommentComposer } from "./composer";
import { PageCommentThreadCard } from "./thread";

type Props = {
  page: TPageInstance;
};

const FILTERS: TPageCommentThreadFilter[] = ["open", "resolved", "all"];

export const PageNavigationPaneCommentsTabPanel = observer(function PageNavigationPaneCommentsTabPanel(props: Props) {
  const { page } = props;
  const { t } = useTranslation();
  const store = usePageComments();
  const pageId = page.id;
  // Same rule the server applies to writing comments: the people who can change the page.
  const canWrite = page.isContentEditable;
  const { data: currentUser } = useUser();
  // mentioned people may resolve their thread too, unless the page is read-only for everyone
  const isPageFrozen = !!page.archived_at || !!page.is_locked;

  // comments are loaded by the page's inline comments bridge, which also reports these ids
  const editorRef = page.editor.editorRef;
  const anchoredIdList = pageId ? store.anchoredIdsByPageId[pageId] : undefined;
  const anchoredIds = useMemo(() => (anchoredIdList ? new Set(anchoredIdList) : undefined), [anchoredIdList]);
  const showError = () =>
    setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") });

  if (!pageId) return null;
  const threads = store.getFilteredThreads(pageId, anchoredIds);
  const hasAnyThread = store.getThreads(pageId).length > 0;
  const activeThreadId = store.activeThreadIdByPageId[pageId] ?? null;
  const counts = store.getThreadCounts(pageId);
  const isMentionedIn = (thread: (typeof threads)[number]) =>
    !!currentUser?.id &&
    [thread.root, ...thread.replies].some((comment) => comment.mention_ids?.includes(currentUser.id));
  const draft = canWrite ? store.draftAnchorByPageId[pageId] : null;

  const discardDraft = () => {
    if (!draft) return;
    editorRef?.removePageComment(draft.anchorId);
    store.setDraftAnchor(pageId, null);
  };

  return (
    <div className="flex size-full flex-col gap-3 overflow-hidden">
      <div className="flex flex-col gap-3 px-4">
        {draft && (
          <div className="flex flex-col gap-2 rounded-md border border-accent-strong p-3">
            <blockquote className="line-clamp-3 border-l-2 border-accent-strong pl-2 text-caption-sm-regular text-secondary">
              {draft.text}
            </blockquote>
            <PageCommentComposer
              pageId={pageId}
              placeholder={t("page_navigation_pane.tabs.comments.placeholder")}
              submitLabel={t("page_navigation_pane.tabs.comments.submit")}
              onCancel={discardDraft}
              onSubmit={async (commentHtml) => {
                try {
                  const comment = await store.createComment(pageId, {
                    comment_html: commentHtml,
                    anchor_id: draft.anchorId,
                    anchor_text: draft.text,
                  });
                  store.setDraftAnchor(pageId, null);
                  store.setActiveThread(pageId, comment.id);
                  if (store.filter === "resolved") store.setFilter("open");
                } catch {
                  showError();
                }
              }}
            />
          </div>
        )}
        {canWrite ? (
          <PageCommentComposer
            pageId={pageId}
            placeholder={t("page_navigation_pane.tabs.comments.placeholder")}
            submitLabel={t("page_navigation_pane.tabs.comments.submit")}
            onSubmit={async (commentHtml) => {
              try {
                const comment = await store.createComment(pageId, { comment_html: commentHtml });
                store.setActiveThread(pageId, comment.id);
                if (store.filter === "resolved") store.setFilter("open");
              } catch {
                showError();
              }
            }}
          />
        ) : (
          <p className="text-caption-sm-regular text-tertiary">{t("page_navigation_pane.tabs.comments.read_only")}</p>
        )}
        <Tabs
          variant="underline"
          stretch="full"
          value={store.filter}
          onValueChange={(value) => store.setFilter(value as TPageCommentThreadFilter)}
        >
          <TabsList>
            {FILTERS.map((filter) => (
              <Tab
                key={filter}
                value={filter}
                label={
                  filter === "all"
                    ? t("page_navigation_pane.tabs.comments.filters.all")
                    : `${t(`page_navigation_pane.tabs.comments.filters.${filter}`)} (${counts[filter]})`
                }
              />
            ))}
          </TabsList>
        </Tabs>
      </div>
      <ScrollArea orientation="vertical">
        <div className="flex flex-col gap-3 px-4 pb-4">
          {threads.length === 0 && !store.isLoadingByPageId[pageId] && (
            <p className="py-6 text-center text-body-xs-regular text-tertiary">
              {hasAnyThread
                ? t("page_navigation_pane.tabs.comments.empty_filtered")
                : t("page_navigation_pane.tabs.comments.empty_state.title")}
            </p>
          )}
          {threads.map((thread) => (
            <PageCommentThreadCard
              key={thread.root.id}
              pageId={pageId}
              thread={thread}
              canWrite={canWrite}
              canResolve={canWrite || (!isPageFrozen && isMentionedIn(thread))}
              isActive={thread.root.id === activeThreadId}
              onFocusAnchor={(anchorId) => editorRef?.scrollToPageComment(anchorId)}
              onThreadDeleted={(anchorId) => editorRef?.removePageComment(anchorId)}
            />
          ))}
        </div>
      </ScrollArea>
    </div>
  );
});
