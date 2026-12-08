/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { Avatar } from "@makeplane/propel/components/avatar";
import { TextButton } from "@makeplane/propel/components/text-button";
import { setToast } from "@plane/blocks/toast";
import type { TPageComment } from "@plane/types";
import { calculateTimeAgo, getFileURL } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
import { useMember } from "@/hooks/store/use-member";
import { useUser } from "@/hooks/store/user";
// local imports
import { PageCommentComposer } from "./composer";
import { getCommentParagraphs, getKeyedCommentParagraphs } from "./helpers";
import { PageCommentHistoryModal } from "./history-modal";

type Props = {
  pageId: string;
  comment: TPageComment;
  canWrite: boolean;
  /** called after the comment is gone for good, e.g. to drop its anchor from the page */
  onDeleted?: () => void;
};

export const PageCommentItem = observer(function PageCommentItem(props: Props) {
  const { pageId, comment, canWrite, onDeleted } = props;
  const { t } = useTranslation();
  const { getUserDetails } = useMember();
  const { data: currentUser } = useUser();
  const { updateComment, removeComment } = usePageComments();
  const [isEditing, setIsEditing] = useState(false);
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);

  const showError = () =>
    setToast({ type: "error", title: "Error!", message: t("page_navigation_pane.tabs.comments.error") });

  if (comment.is_removed) {
    return (
      <p className="text-body-xs-regular text-tertiary italic">{t("page_navigation_pane.tabs.comments.removed")}</p>
    );
  }

  const author = comment.actor ? getUserDetails(comment.actor) : undefined;
  const isOwn = !!currentUser?.id && comment.actor === currentUser.id;
  const canChange = canWrite && isOwn;

  const handleDelete = async () => {
    if (!isConfirmingDelete) {
      setIsConfirmingDelete(true);
      return;
    }
    try {
      await removeComment(pageId, comment.id);
      onDeleted?.();
    } catch {
      showError();
      setIsConfirmingDelete(false);
    }
  };

  return (
    <div className="flex gap-2">
      <Avatar
        alt={author?.display_name}
        fallback={author?.display_name?.[0]?.toUpperCase()}
        src={getFileURL(author?.avatar_url ?? "")}
        size="sm"
      />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-baseline gap-x-2 text-caption-sm-regular text-tertiary">
          <span className="text-body-xs-medium text-primary">{author?.display_name}</span>
          <span>{calculateTimeAgo(comment.created_at)}</span>
          {comment.edited_at && (
            <TextButton
              size="md"
              variant="secondary"
              onClick={() => setIsHistoryOpen(true)}
              label={`(${t("page_navigation_pane.tabs.comments.edited")})`}
            />
          )}
        </div>
        {isEditing ? (
          <PageCommentComposer
            placeholder={t("page_navigation_pane.tabs.comments.placeholder")}
            submitLabel={t("page_navigation_pane.tabs.comments.save")}
            initialText={getCommentParagraphs(comment.comment_html).join("\n")}
            onCancel={() => setIsEditing(false)}
            onSubmit={async (commentHtml) => {
              try {
                await updateComment(pageId, comment.id, { comment_html: commentHtml });
                setIsEditing(false);
              } catch {
                showError();
              }
            }}
          />
        ) : (
          <div className="flex flex-col gap-1 text-body-xs-regular break-words text-primary">
            {getKeyedCommentParagraphs(comment.comment_html).map((paragraph) => (
              <p key={paragraph.key}>{paragraph.text}</p>
            ))}
          </div>
        )}
        {canChange && !isEditing && (
          <div className="flex gap-3">
            <TextButton
              size="md"
              variant="secondary"
              onClick={() => setIsEditing(true)}
              label={t("page_navigation_pane.tabs.comments.edit")}
            />
            <TextButton
              size="md"
              variant="secondary"
              onClick={() => void handleDelete()}
              onBlur={() => setIsConfirmingDelete(false)}
              label={
                isConfirmingDelete
                  ? t("page_navigation_pane.tabs.comments.confirm_delete")
                  : t("page_navigation_pane.tabs.comments.delete")
              }
            />
          </div>
        )}
      </div>
      <PageCommentHistoryModal
        isOpen={isHistoryOpen}
        onClose={() => setIsHistoryOpen(false)}
        pageId={pageId}
        comment={comment}
      />
    </div>
  );
});
