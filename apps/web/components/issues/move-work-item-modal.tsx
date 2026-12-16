/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import type { EIssuesStoreType, TIssue } from "@plane/types";
// components
import { MoveToModal } from "@/components/move/move-to-modal";
// hooks
import { useIssues } from "@/hooks/store/use-issues";
import { useAppRouter } from "@/hooks/use-app-router";

type Props = {
  issue: TIssue;
  workspaceSlug: string;
  isOpen: boolean;
  onClose: () => void;
  /** The list the item is shown in; it leaves that list once it moves. */
  storeType?: EIssuesStoreType;
  /** On a detail page or peek, follow the item to its new key. */
  navigateOnMove?: boolean;
};

export const MoveWorkItemModal = observer(function MoveWorkItemModal(props: Props) {
  const { issue, workspaceSlug, isOpen, onClose, storeType, navigateOnMove = false } = props;
  const router = useAppRouter();
  const { issues } = useIssues(storeType);

  if (!issue.project_id) return null;

  return (
    <MoveToModal
      kind="issue"
      isOpen={isOpen}
      onClose={onClose}
      workspaceSlug={workspaceSlug}
      projectId={issue.project_id}
      entityId={issue.id}
      onMoved={(result) => {
        if (navigateOnMove) {
          router.push(`/${result.workspace_slug}/browse/${result.key}/`);
          return;
        }
        // Sub-items moved too; none of them belong to this project's lists any more.
        if (issues && "removeIssueFromList" in issues) {
          result.moved.forEach((item) => issues.removeIssueFromList(item.id));
        }
      }}
    />
  );
});
