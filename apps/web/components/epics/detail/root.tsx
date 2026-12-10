/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import type { EditorRefApi } from "@plane/editor";
import { useTranslation } from "@plane/i18n";
import { setToast } from "@plane/blocks/toast";
import type { TIssue, TNameDescriptionLoader } from "@plane/types";
import { EFileAssetType, EIssueServiceType, EIssuesStoreType } from "@plane/types";
// components
import { DescriptionInput } from "@/components/editor/rich-text/description-input";
import { IssueDetailWidgets } from "@/components/issues/issue-detail-widgets";
import { DescriptionOverflow } from "@/components/issues/issue-detail/description-overflow";
import { IssueDetailMetaRow } from "@/components/issues/issue-detail/detail-meta-row";
import { IssueActivity } from "@/components/issues/issue-detail/issue-activity";
import type { TIssueOperations } from "@/components/issues/issue-detail/root";
import { NameDescriptionUpdateStatus } from "@/components/issues/issue-update-status";
import { IssuePeekOverview } from "@/components/issues/peek-overview";
import { IssueTitleInput } from "@/components/issues/title-input";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { useIssues } from "@/hooks/store/use-issues";
import { useUserPermissions } from "@/hooks/store/user";
import { useAppRouter } from "@/hooks/use-app-router";
// local imports
import { EpicProgress } from "../progress";

type Props = {
  workspaceSlug: string;
  projectId: string;
  epicId: string;
};

/**
 * An epic's page: title, properties, description, progress, its work items, links, attachments and
 * activity. Writes go through the epics endpoints; activity and comments use the work item ones,
 * which serve any issue of the project, so the existing activity components work unchanged.
 */
export const EpicDetailRoot = observer(function EpicDetailRoot(props: Props) {
  const { workspaceSlug, projectId, epicId } = props;
  // refs
  const editorRef = useRef<EditorRefApi>(null);
  // states
  const [isSubmitting, setIsSubmitting] = useState<TNameDescriptionLoader>("saved");
  // router
  const router = useAppRouter();
  // store hooks
  const { t } = useTranslation();
  const { allowPermissions } = useUserPermissions();
  const {
    issue: { getIssueById },
    fetchIssue,
  } = useIssueDetail(EIssueServiceType.EPICS);
  const { activity, comment } = useIssueDetail(EIssueServiceType.ISSUES);
  const {
    issues: { updateIssue, removeIssue },
  } = useIssues(EIssuesStoreType.EPIC);
  // derived values
  const epic = getIssueById(epicId);
  const isEditable = allowPermissions(
    [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
    EUserPermissionsLevel.PROJECT,
    workspaceSlug,
    projectId
  );

  useEffect(() => {
    void activity.fetchActivities(workspaceSlug, projectId, epicId);
    void comment.fetchComments(workspaceSlug, projectId, epicId);
  }, [activity, comment, workspaceSlug, projectId, epicId]);

  useEffect(() => {
    if (isSubmitting !== "submitted") return;
    const timer = setTimeout(() => setIsSubmitting("saved"), 2000);
    return () => clearTimeout(timer);
  }, [isSubmitting]);

  const epicOperations: TIssueOperations = useMemo(
    () => ({
      fetch: async (slug: string, pid: string, id: string) => {
        await fetchIssue(slug, pid, id);
      },
      update: async (slug: string, pid: string, id: string, data: Partial<TIssue>) => {
        try {
          await updateIssue(slug, pid, id, data);
          void activity.fetchActivities(slug, pid, id);
        } catch {
          setToast({
            type: "error",
            title: t("common.error.label"),
            message: t("entity.update.failed", { entity: t("common.epic") }),
          });
        }
      },
      remove: async (slug: string, pid: string, id: string) => {
        await removeIssue(slug, pid, id);
        router.push(`/${slug}/projects/${pid}/epics`);
      },
    }),
    [fetchIssue, updateIssue, removeIssue, activity, router, t]
  );

  if (!epic) return null;

  const disabled = !isEditable;

  return (
    <div className="h-full w-full overflow-y-auto px-8 py-6">
      <div className="mx-auto flex max-w-[960px] flex-col gap-4 pb-6">
        <div className="flex h-6 items-center justify-end">
          <NameDescriptionUpdateStatus isSubmitting={isSubmitting} />
        </div>
        <IssueTitleInput
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          issueId={epicId}
          isSubmitting={isSubmitting}
          setIsSubmitting={(value) => setIsSubmitting(value)}
          issueOperations={epicOperations}
          disabled={disabled}
          value={epic.name}
          containerClassName="-ml-3 [&_textarea]:block [&_textarea]:px-3 [&_textarea]:text-h3-semibold"
          readOnlyClassName="text-h3-semibold"
        />
        <IssueDetailMetaRow
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          issueId={epicId}
          issueOperations={epicOperations}
          disabled={disabled}
        />
        <DescriptionOverflow>
          <DescriptionInput
            issueSequenceId={epic.sequence_id}
            containerClassName="-ml-6 border-none p-0! pl-6!"
            disabled={disabled}
            editorRef={editorRef}
            entityId={epicId}
            fileAssetType={EFileAssetType.ISSUE_DESCRIPTION}
            initialValue={epic.description_html}
            key={epicId}
            onSubmit={async (value) => {
              await epicOperations.update(workspaceSlug, projectId, epicId, {
                description_html: value.description_html,
              });
            }}
            projectId={projectId}
            setIsSubmitting={(value) => setIsSubmitting(value)}
            workspaceSlug={workspaceSlug}
          />
        </DescriptionOverflow>
        <EpicProgress workspaceSlug={workspaceSlug} projectId={projectId} epicId={epicId} />
        {/* Relations are left out: the relation endpoints only accept work items. */}
        <IssueDetailWidgets
          workspaceSlug={workspaceSlug}
          projectId={projectId}
          issueId={epicId}
          disabled={disabled}
          renderWidgetModals
          issueServiceType={EIssueServiceType.EPICS}
          hideWidgets={["relations"]}
        />
        <IssueActivity workspaceSlug={workspaceSlug} projectId={projectId} issueId={epicId} disabled={disabled} />
      </div>
      {/* opens the epic's work items */}
      <IssuePeekOverview />
    </div>
  );
});
