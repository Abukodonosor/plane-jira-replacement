/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import type { EditorRefApi } from "@plane/editor";
import type { TIssueComment, TCommentsOperations } from "@plane/types";
// local imports
import { CommentQuickActions } from "../quick-actions";
import { CommentCardDisplay } from "./display";
import type { TCommentAttachmentUpload } from "../use-comment-file-attachments";

type TCommentCard = {
  workspaceSlug: string;
  entityId: string;
  comment: TIssueComment | undefined;
  activityOperations: TCommentsOperations;
  ends: "top" | "bottom" | undefined;
  showAccessSpecifier: boolean;
  showCopyLinkOption: boolean;
  enableReplies: boolean;
  disabled?: boolean;
  projectId?: string;
  uploadAttachment?: TCommentAttachmentUpload;
};

export const CommentCard = observer(function CommentCard(props: TCommentCard) {
  const {
    workspaceSlug,
    entityId,
    comment,
    activityOperations,
    ends,
    showAccessSpecifier,
    showCopyLinkOption,
    disabled = false,
    projectId,
    uploadAttachment,
  } = props;
  // states
  const [isEditing, setIsEditing] = useState(false);
  // refs
  const readOnlyEditorRef = useRef<EditorRefApi>(null);
  // derived values
  const workspaceId = comment?.workspace;

  if (!comment || !workspaceId) return null;

  return (
    <CommentCardDisplay
      activityOperations={activityOperations}
      entityId={entityId}
      comment={comment}
      disabled={disabled}
      projectId={projectId}
      readOnlyEditorRef={readOnlyEditorRef}
      showAccessSpecifier={showAccessSpecifier}
      workspaceId={workspaceId}
      workspaceSlug={workspaceSlug}
      isEditing={isEditing}
      setIsEditing={setIsEditing}
      uploadAttachment={uploadAttachment}
      showConnector={ends !== "bottom"}
      renderQuickActions={() => (
        <CommentQuickActions
          activityOperations={activityOperations}
          comment={comment}
          setEditMode={() => setIsEditing(true)}
          showAccessSpecifier={showAccessSpecifier}
          showCopyLinkOption={showCopyLinkOption}
        />
      )}
    />
  );
});
