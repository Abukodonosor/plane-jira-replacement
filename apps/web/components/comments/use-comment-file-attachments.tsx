/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useRef, useState } from "react";
import type { ClipboardEvent, DragEvent, RefObject } from "react";
import { setToast } from "@plane/blocks/toast";
import { ACCEPTED_IMAGE_MIME_TYPES } from "@plane/editor";
import type { EditorRefApi } from "@plane/editor";
import { useTranslation } from "@plane/i18n";
import { buildCommentAttachmentLinksHtml, routeCommentFiles } from "@plane/utils";
import type { TCommentAttachmentLink } from "@plane/utils";
// hooks
import { useFileSize } from "@/hooks/use-file-size";

/** Uploads one file as an attachment of the comment's work item; resolves to its name and app URL. */
export type TCommentAttachmentUpload = (file: File) => Promise<TCommentAttachmentLink>;

/**
 * Lets a comment editor take files it cannot embed (PDFs, archives, documents…): pasted,
 * dropped or picked with the paperclip, they are uploaded as work item attachments and linked
 * in the comment. Images keep going to the editor, which embeds them as before.
 *
 * Paste and drop are taken in the capture phase, before the editor sees them: the editor's own
 * handler accepts any file event and silently drops what it cannot embed.
 */
export const useCommentFileAttachments = (
  editorRef: RefObject<EditorRefApi | null>,
  uploadAttachment: TCommentAttachmentUpload | undefined
) => {
  const { t } = useTranslation();
  const { maxFileSize } = useFileSize();
  const [isAttaching, setIsAttaching] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const attachFiles = useCallback(
    async (files: File[]) => {
      if (!uploadAttachment || files.length === 0) return;
      const tooLarge = files.filter((file) => file.size > maxFileSize);
      if (tooLarge.length) {
        setToast({
          type: "error",
          title: t("toast.error"),
          message: t("attachment.file_size_limit", { size: maxFileSize / 1024 / 1024 }),
        });
      }
      setIsAttaching(true);
      const links: TCommentAttachmentLink[] = [];
      try {
        // One at a time: the server checks type and size per file, and a failure should not
        // lose the files that did upload.
        for (const file of files.filter((f) => f.size <= maxFileSize)) {
          try {
            // oxlint-disable-next-line no-await-in-loop -- sequential on purpose, see above
            links.push(await uploadAttachment(file));
          } catch {
            setToast({
              type: "error",
              title: t("toast.error"),
              message: t("attachment.error"),
            });
          }
        }
      } finally {
        setIsAttaching(false);
      }
      const html = buildCommentAttachmentLinksHtml(links);
      if (html) editorRef.current?.setEditorValueAtCursorPosition(html);
    },
    [editorRef, maxFileSize, t, uploadAttachment]
  );

  const takeFiles = useCallback(
    (event: ClipboardEvent | DragEvent, files: File[]) => {
      if (!uploadAttachment) return;
      if (routeCommentFiles(files, ACCEPTED_IMAGE_MIME_TYPES) !== "attachments") return;
      event.preventDefault();
      event.stopPropagation();
      void attachFiles(files);
    },
    [attachFiles, uploadAttachment]
  );

  return {
    enabled: !!uploadAttachment,
    isAttaching,
    captureHandlers: {
      onPasteCapture: (event: ClipboardEvent) => takeFiles(event, Array.from(event.clipboardData?.files ?? [])),
      onDropCapture: (event: DragEvent) => takeFiles(event, Array.from(event.dataTransfer?.files ?? [])),
    },
    openFilePicker: () => inputRef.current?.click(),
    fileInput: uploadAttachment ? (
      <input
        ref={inputRef}
        type="file"
        multiple
        hidden
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = "";
          void attachFiles(files);
        }}
      />
    ) : null,
  };
};
