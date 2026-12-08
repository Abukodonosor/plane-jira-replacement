/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { ScrollArea } from "@makeplane/propel/components/scroll-area";
import { Tab, Tabs, TabsList } from "@makeplane/propel/components/tabs";
import { setToast } from "@plane/blocks/toast";
import type { TPageCommentThreadFilter } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
// store
import type { TPageInstance } from "@/store/pages/base-page";
// local imports
import { PageCommentComposer } from "./composer";
import { PageCommentThreadCard } from "./thread";

type Props = {
  page: TPageInstance;
  /** comment mark ids present in the page, once known; used to spot threads whose text is gone */
  anchoredIds?: Set<string>;
  onFocusAnchor?: (anchorId: string) => void;
  onThreadDeleted?: (anchorId: string) => void;
};

const FILTERS: TPageCommentThreadFilter[] = ["open", "resolved", "all"];

export const PageNavigationPaneCommentsTabPanel = observer(function PageNavigationPaneCommentsTabPanel(props: Props) {
  const { page, anchoredIds, onFocusAnchor, onThreadDeleted } = props;
  const { t } = useTranslation();
  const store = usePageComments();
  const pageId = page.id;
  // Same rule the server applies to writing comments: the people who can change the page.
  const canWrite = page.isContentEditable;

  useEffect(() => {
    if (!pageId) return;
    store
      .fetchComments(pageId)
      .catch(() =>
        setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") })
      );
  }, [pageId, store, t]);

  if (!pageId) return null;
  const threads = store.getFilteredThreads(pageId, anchoredIds);
  const hasAnyThread = store.getThreads(pageId).length > 0;
  const activeThreadId = store.activeThreadIdByPageId[pageId] ?? null;

  return (
    <div className="flex size-full flex-col gap-3 overflow-hidden">
      <div className="flex flex-col gap-3 px-4">
        {canWrite ? (
          <PageCommentComposer
            placeholder={t("page_navigation_pane.tabs.comments.placeholder")}
            submitLabel={t("page_navigation_pane.tabs.comments.submit")}
            onSubmit={async (commentHtml) => {
              try {
                const comment = await store.createComment(pageId, { comment_html: commentHtml });
                store.setActiveThread(pageId, comment.id);
                if (store.filter === "resolved") store.setFilter("open");
              } catch {
                setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") });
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
              <Tab key={filter} value={filter} label={t(`page_navigation_pane.tabs.comments.filters.${filter}`)} />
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
              isActive={thread.root.id === activeThreadId}
              onFocusAnchor={onFocusAnchor}
              onThreadDeleted={onThreadDeleted}
            />
          ))}
        </div>
      </ScrollArea>
    </div>
  );
});
