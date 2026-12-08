/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { IconButton } from "@makeplane/propel/components/icon-button";
import { TextButton } from "@makeplane/propel/components/text-button";
import { AddOutline, CloseOutline } from "@makeplane/propel/icons";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
// hooks
import { useFileSize } from "@/hooks/use-file-size";
// services
import { PageAttachmentService } from "@/services/page/page-attachment.service";
import type { TPageAttachment } from "@/services/page/page-attachment.service";

const service = new PageAttachmentService();

export const pageAttachmentsKey = (pageId: string) => `PAGE_ATTACHMENTS_${pageId}`;

type Props = { workspaceSlug: string; projectId: string; pageId: string; canEdit: boolean };

/**
 * Files attached to a page, of any type. The server stores everything but safe images as plain
 * binary and serves downloads as attachments, so nothing attached here is rendered in the
 * browser; who can see and change them follows the page's own visibility.
 */
export const PageAttachments = observer(function PageAttachments(props: Props) {
  const { workspaceSlug, projectId, pageId, canEdit } = props;
  const { t } = useTranslation();
  const { maxFileSize } = useFileSize();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [toDelete, setToDelete] = useState<TPageAttachment | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const { data: attachments = [], mutate } = useSWR(pageAttachmentsKey(pageId), () =>
    service.list(workspaceSlug, projectId, pageId)
  );

  const showError = (error: unknown) =>
    setToast({
      type: "error",
      title: t("toast.error"),
      message: (error as { error?: string } | undefined)?.error || t("attachment.error"),
    });

  const handleFiles = async (files: File[]) => {
    const tooLarge = files.filter((file) => file.size > maxFileSize);
    if (tooLarge.length)
      setToast({
        type: "error",
        title: t("toast.error"),
        message: t("attachment.file_size_limit", { size: maxFileSize / 1024 / 1024 }),
      });
    setIsUploading(true);
    try {
      // One at a time, so one failure does not lose the files that did upload.
      for (const file of files.filter((f) => f.size <= maxFileSize)) {
        try {
          // oxlint-disable-next-line no-await-in-loop -- sequential on purpose, see above
          await service.upload(workspaceSlug, projectId, pageId, file, file.type);
        } catch (error) {
          showError(error);
        }
      }
    } finally {
      setIsUploading(false);
      await mutate();
    }
  };

  const handleDelete = async () => {
    if (!toDelete) return;
    setIsDeleting(true);
    try {
      await service.remove(workspaceSlug, projectId, pageId, toDelete.id);
      await mutate();
      setToDelete(null);
    } catch (error) {
      showError(error);
    } finally {
      setIsDeleting(false);
    }
  };

  if (!canEdit && attachments.length === 0) return null;

  return (
    <div className="flex max-h-40 flex-shrink-0 flex-wrap items-center gap-2 overflow-y-auto border-t border-subtle px-4 py-2">
      <ConfirmDialog
        isOpen={toDelete !== null}
        handleClose={() => setToDelete(null)}
        handleSubmit={() => void handleDelete()}
        isSubmitting={isDeleting}
        title={t("attachment.delete")}
        content={<>{toDelete?.name}</>}
      />
      {attachments.map((attachment) => (
        <span key={attachment.id} className="flex items-center gap-1 rounded-sm bg-layer-1 px-2 py-1">
          <a
            href={service.downloadUrl(workspaceSlug, projectId, pageId, attachment.id)}
            className="max-w-60 truncate text-caption-sm-regular hover:underline"
          >
            📎 {attachment.name}
          </a>
          {canEdit && (
            <IconButton
              variant="ghost"
              size="xs"
              icon={<CloseOutline className="size-3" />}
              onClick={() => setToDelete(attachment)}
              aria-label={`${t("common.delete")}: ${attachment.name}`}
            />
          )}
        </span>
      ))}
      {canEdit && (
        <>
          <input
            ref={inputRef}
            type="file"
            multiple
            hidden
            onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              event.target.value = "";
              void handleFiles(files);
            }}
          />
          <TextButton
            size="md"
            variant="secondary"
            icon={<AddOutline className="size-3.5" />}
            label={isUploading ? t("common.loading") : t("common.attach")}
            disabled={isUploading}
            onClick={() => inputRef.current?.click()}
          />
        </>
      )}
    </div>
  );
});
