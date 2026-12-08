/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { TextButton } from "@makeplane/propel/components/text-button";
import { setToast } from "@plane/blocks/toast";
import type { TPageCommentThread } from "@plane/utils";
import { cn } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
// local imports
import { PageCommentItem } from "./comment-item";
import { PageCommentComposer } from "./composer";

type Props = {
  pageId: string;
  thread: TPageCommentThread;
  canWrite: boolean;
  isActive: boolean;
  /** show the thread's text in the page, for inline threads still anchored there */
  onFocusAnchor?: (anchorId: string) => void;
  /** the thread is gone: drop its anchor from the page */
  onThreadDeleted?: (anchorId: string) => void;
};

export const PageCommentThreadCard = observer(function PageCommentThreadCard(props: Props) {
  const { pageId, thread, canWrite, isActive, onFocusAnchor, onThreadDeleted } = props;
  const { root, replies, isResolved, isDetached } = thread;
  const { t } = useTranslation();
  const { createComment, resolveThread, reopenThread, setActiveThread } = usePageComments();
  const [isReplying, setIsReplying] = useState(false);

  const showError = () =>
    setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") });

  const toggleResolved = async () => {
    try {
      if (isResolved) await reopenThread(pageId, root.id);
      else await resolveThread(pageId, root.id);
    } catch {
      showError();
    }
  };

  const handleSelect = () => {
    setActiveThread(pageId, root.id);
    if (root.anchor_id && !isDetached) onFocusAnchor?.(root.anchor_id);
  };

  return (
    <article
      aria-label={root.anchor_text || undefined}
      className={cn("flex flex-col gap-3 rounded-md border border-subtle p-3", {
        "border-accent-strong": isActive,
        "opacity-70": isResolved,
      })}
      // focus the thread (and its text in the page) without stealing clicks from its controls
      onClickCapture={handleSelect}
    >
      {root.anchor_id && (
        <blockquote className="border-l-2 border-accent-strong pl-2 text-caption-sm-regular text-secondary">
          <span className={cn("line-clamp-2", { "line-through": isDetached })}>{root.anchor_text}</span>
          {isDetached && (
            <span className="mt-1 block text-tertiary">{t("page_navigation_pane.tabs.comments.text_removed")}</span>
          )}
        </blockquote>
      )}
      <PageCommentItem
        pageId={pageId}
        comment={root}
        canWrite={canWrite}
        onDeleted={() => {
          // with replies the thread stays (as a removed placeholder), so does its anchor
          if (replies.length === 0 && root.anchor_id) onThreadDeleted?.(root.anchor_id);
        }}
      />
      {replies.length > 0 && (
        <div className="flex flex-col gap-3 border-l border-subtle pl-3">
          {replies.map((reply) => (
            <PageCommentItem
              key={reply.id}
              pageId={pageId}
              comment={reply}
              canWrite={canWrite}
              onDeleted={() => {
                // the last reply under a removed starter takes the whole thread with it
                if (root.is_removed && replies.length === 1 && root.anchor_id) onThreadDeleted?.(root.anchor_id);
              }}
            />
          ))}
        </div>
      )}
      {canWrite && (
        <div className="flex flex-col gap-2">
          {isReplying ? (
            <PageCommentComposer
              placeholder={t("page_navigation_pane.tabs.comments.reply_placeholder")}
              submitLabel={t("page_navigation_pane.tabs.comments.reply")}
              onCancel={() => setIsReplying(false)}
              onSubmit={async (commentHtml) => {
                try {
                  await createComment(pageId, { comment_html: commentHtml, parent: root.id });
                  setIsReplying(false);
                } catch {
                  showError();
                }
              }}
            />
          ) : (
            <div className="flex gap-3">
              {!isResolved && (
                <TextButton
                  size="md"
                  variant="primary"
                  onClick={() => setIsReplying(true)}
                  label={t("page_navigation_pane.tabs.comments.reply")}
                />
              )}
              <TextButton
                size="md"
                variant="secondary"
                onClick={() => void toggleResolved()}
                label={
                  isResolved
                    ? t("page_navigation_pane.tabs.comments.reopen")
                    : t("page_navigation_pane.tabs.comments.resolve")
                }
              />
            </div>
          )}
        </div>
      )}
    </article>
  );
});
