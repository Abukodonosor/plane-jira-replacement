/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import type { TPageComment, TPageCommentEdit } from "@plane/types";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
// local imports
import { getKeyedCommentParagraphs } from "./helpers";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  pageId: string;
  comment: TPageComment;
};

export const PageCommentHistoryModal = observer(function PageCommentHistoryModal(props: Props) {
  const { isOpen, onClose, pageId, comment } = props;
  const { t } = useTranslation();
  const { fetchHistory } = usePageComments();
  const [edits, setEdits] = useState<TPageCommentEdit[] | null>(null);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    let isCurrent = true;
    setEdits(null);
    setHasError(false);
    fetchHistory(pageId, comment.id)
      .then((result) => isCurrent && setEdits(result))
      .catch(() => isCurrent && setHasError(true));
    return () => {
      isCurrent = false;
    };
  }, [isOpen, pageId, comment.id, comment.edited_at, fetchHistory]);

  const formatWhen = (date: string) => `${renderFormattedDate(date)} ${renderFormattedTime(date, "12-hour")}`;
  // Each edit row keeps the text from before that edit, so a version runs from the previous
  // edit (or the comment's creation) until the edit that replaced it. Newest first.
  const versions: { key: string; html: string; since: string }[] = [];
  if (edits) {
    versions.push({
      key: "current",
      html: comment.comment_html,
      since: edits.length > 0 ? edits[edits.length - 1].created_at : comment.created_at,
    });
    for (let index = edits.length - 1; index >= 0; index -= 1) {
      versions.push({
        key: edits[index].id,
        html: edits[index].comment_html,
        since: index > 0 ? edits[index - 1].created_at : comment.created_at,
      });
    }
  }

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{t("page_navigation_pane.tabs.comments.history_title")}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            {hasError && (
              <p className="text-body-xs-regular text-danger-primary">
                {t("page_navigation_pane.tabs.comments.error")}
              </p>
            )}
            {edits?.length === 0 && (
              <p className="text-body-xs-regular text-tertiary">
                {t("page_navigation_pane.tabs.comments.history_empty")}
              </p>
            )}
            <ol className="flex flex-col gap-3">
              {versions.map((version, index) => (
                <li key={version.key} className="rounded-md border border-subtle p-3">
                  <p className="mb-1 text-caption-sm-regular text-tertiary">
                    {index === 0 ? `${t("page_navigation_pane.tabs.comments.current_version")} · ` : ""}
                    {formatWhen(version.since)}
                  </p>
                  {getKeyedCommentParagraphs(version.html).map((paragraph) => (
                    <p
                      key={paragraph.key}
                      className={
                        index === 0 ? "text-body-xs-regular text-primary" : "text-body-xs-regular text-secondary"
                      }
                    >
                      {paragraph.text}
                    </p>
                  ))}
                </li>
              ))}
            </ol>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t("page_navigation_pane.tabs.comments.close")}
            onClick={onClose}
          />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
});
