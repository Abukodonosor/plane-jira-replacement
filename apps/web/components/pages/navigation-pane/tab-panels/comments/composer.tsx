/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { Button } from "@makeplane/propel/components/button";
import { TextArea } from "@makeplane/propel/components/text-area";
import { plainTextToCommentHtml } from "@plane/utils";

type Props = {
  placeholder: string;
  submitLabel: string;
  initialText?: string;
  onSubmit: (commentHtml: string) => Promise<void>;
  onCancel?: () => void;
};

/** Plain-text comment input: formatting and mentions are not part of page comments yet. */
export function PageCommentComposer(props: Props) {
  const { placeholder, submitLabel, initialText = "", onSubmit, onCancel } = props;
  const { t } = useTranslation();
  const [text, setText] = useState(initialText);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const commentHtml = plainTextToCommentHtml(text);

  const handleSubmit = async () => {
    if (!commentHtml || isSubmitting) return;
    setIsSubmitting(true);
    try {
      await onSubmit(commentHtml);
      setText("");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <TextArea
        size="md"
        surface="field"
        autoResize
        maxRows={8}
        aria-label={placeholder}
        placeholder={placeholder}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            void handleSubmit();
          }
          if (e.key === "Escape" && onCancel) onCancel();
        }}
      />
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t("page_navigation_pane.tabs.comments.cancel")}
            onClick={onCancel}
          />
        )}
        <Button
          variant="primary"
          size="sm"
          stretch="auto"
          label={submitLabel}
          disabled={!commentHtml || isSubmitting}
          onClick={() => void handleSubmit()}
        />
      </div>
    </div>
  );
}
