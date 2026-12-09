/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { CalendarOutline, EpicOutline, ProjectsOutline } from "@makeplane/propel/icons";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { EmptyStateDetailed } from "@plane/blocks/empty-state";
import { DateSelect } from "@plane/blocks/property-select";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TInitiativePayload, TInitiativeProgress, TInitiativeStatus } from "@plane/types";
import { getDate, renderFormattedPayloadDate } from "@plane/utils";
// components
import { ProjectSelect } from "@/components/dropdowns/project/project-select";
// hooks
import { useInitiative } from "@/hooks/store/use-initiative";
import { useUser, useUserPermissions, useUserProfile } from "@/hooks/store/user";
import { useAppRouter } from "@/hooks/use-app-router";
// local
import { INITIATIVE_STATUSES } from "./constants";
import { InitiativeFormModal } from "./form-modal";
import { InitiativeLeadSelect } from "./lead-select";
import { InitiativeLinkEpicModal } from "./link-epic-modal";
import { InitiativeProgressBar } from "./progress";

type Props = {
  workspaceSlug: string;
  initiativeId: string;
};

const LINKING_ROLES = [EUserPermissions.ADMIN, EUserPermissions.MEMBER];

type LinkedRowProps = {
  icon: React.ReactNode;
  label: string;
  href: string;
  progress: TInitiativeProgress;
  canUnlink: boolean;
  onUnlink: () => Promise<void>;
};

function LinkedRow({ icon, label, href, progress, canUnlink, onUnlink }: LinkedRowProps) {
  const { t } = useTranslation();
  const [isUnlinking, setIsUnlinking] = useState(false);

  const handleUnlink = async () => {
    setIsUnlinking(true);
    try {
      await onUnlink();
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t("initiative.error_link") });
    } finally {
      setIsUnlinking(false);
    }
  };

  return (
    <li className="flex items-center gap-4 border-b border-subtle py-3 last:border-b-0">
      {icon}
      <Link href={href} className="min-w-0 flex-1 truncate text-body-sm-regular text-primary hover:underline">
        {label}
      </Link>
      <InitiativeProgressBar progress={progress} />
      {canUnlink && (
        <Button
          variant="ghost"
          size="sm"
          stretch="auto"
          label={t("initiative.unlink")}
          loading={isUnlinking}
          onClick={() => void handleUnlink()}
        />
      )}
    </li>
  );
}

export const InitiativeDetailRoot = observer(function InitiativeDetailRoot({ workspaceSlug, initiativeId }: Props) {
  const { t } = useTranslation();
  const router = useAppRouter();
  const { data: currentUser } = useUser();
  const { data: userProfile } = useUserProfile();
  const { allowPermissions } = useUserPermissions();
  const {
    getInitiativeById,
    projectsByInitiativeId,
    epicsByInitiativeId,
    fetchInitiative,
    fetchLinks,
    updateInitiative,
    deleteInitiative,
    linkProject,
    unlinkProject,
    unlinkEpic,
  } = useInitiative();

  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isLinkEpicOpen, setIsLinkEpicOpen] = useState(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const { error } = useSWR(`INITIATIVE_${workspaceSlug}_${initiativeId}`, async () => {
    await Promise.all([fetchInitiative(workspaceSlug, initiativeId), fetchLinks(workspaceSlug, initiativeId)]);
    return true;
  });

  const initiative = getInitiativeById(initiativeId);
  const projects = projectsByInitiativeId[initiativeId];
  const epics = epicsByInitiativeId[initiativeId];

  if (error && !initiative)
    return (
      <div className="grid size-full place-items-center">
        <EmptyStateDetailed assetKey="initiative" title={t("initiative.not_found")} />
      </div>
    );
  if (!initiative) return null;

  const canLinkIn = (projectId: string) =>
    allowPermissions(LINKING_ROLES, EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  const canDelete =
    allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE, workspaceSlug) ||
    initiative.created_by === currentUser?.id;

  const update = async (payload: TInitiativePayload) => {
    try {
      await updateInitiative(workspaceSlug, initiativeId, payload);
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t("initiative.error_save") });
    }
  };

  const handleLinkProject = async (projectId: string | null) => {
    if (!projectId) return;
    try {
      await linkProject(workspaceSlug, initiativeId, projectId);
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t("initiative.error_link") });
    }
  };

  const handleDelete = async () => {
    setIsDeleting(true);
    try {
      await deleteInitiative(workspaceSlug, initiativeId);
      setToast({ type: "success", title: t("toast.success"), message: t("initiative.deleted") });
      router.push(`/${workspaceSlug}/initiatives`);
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t("initiative.error_save") });
      setIsDeleting(false);
    }
  };

  const startDate = getDate(initiative.start_date) ?? null;
  const targetDate = getDate(initiative.target_date) ?? null;
  const linkedProjectIds = new Set(projects?.map((project) => project.id) ?? initiative.project_ids);

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-8 px-6 py-8">
      <section className="flex flex-col gap-3">
        <div className="flex items-start justify-between gap-4">
          <h2 className="text-h4-medium break-words text-primary">{initiative.name}</h2>
          <div className="flex flex-shrink-0 items-center gap-2">
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label={t("common.edit")}
              onClick={() => setIsEditOpen(true)}
            />
            {canDelete && (
              <Button
                variant="ghost"
                size="md"
                stretch="auto"
                label={t("common.delete")}
                onClick={() => setIsDeleteOpen(true)}
              />
            )}
          </div>
        </div>
        {initiative.description && (
          <p className="text-body-sm-regular whitespace-pre-wrap text-secondary">{initiative.description}</p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <SelectField<TInitiativeStatus>
            aria-label={t("common.status")}
            size="md"
            width="fit"
            value={initiative.status}
            onValueChange={(status) => {
              if (status) void update({ status });
            }}
            options={INITIATIVE_STATUSES.map((option) => ({ value: option.value, label: t(option.i18nKey) }))}
          />
          <InitiativeLeadSelect
            value={initiative.lead_id}
            onChange={(leadId) => void update({ lead_id: leadId })}
            variant="pill-md"
          />
          <DateSelect
            value={startDate}
            onChange={(date) => void update({ start_date: date ? renderFormattedPayloadDate(date) : null })}
            maxDate={targetDate ?? undefined}
            placeholder={t("start_date")}
            icon={<CalendarOutline />}
            weekStartsOn={userProfile?.start_of_the_week}
            clearable
            clearLabel={t("common.clear")}
            variant="pill-md"
          />
          <DateSelect
            value={targetDate}
            onChange={(date) => void update({ target_date: date ? renderFormattedPayloadDate(date) : null })}
            minDate={startDate ?? undefined}
            placeholder={t("target_date")}
            icon={<CalendarOutline />}
            weekStartsOn={userProfile?.start_of_the_week}
            clearable
            clearLabel={t("common.clear")}
            variant="pill-md"
          />
        </div>
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-body-md-medium text-primary">{t("common.progress")}</h3>
        <InitiativeProgressBar progress={initiative.progress} showPoints />
      </section>

      <section className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-body-md-medium text-primary">{t("common.projects")}</h3>
          <ProjectSelect
            value={null}
            onChange={(projectId) => void handleLinkProject(projectId)}
            filterOption={(projectId) => !linkedProjectIds.has(projectId) && canLinkIn(projectId)}
            placeholder={t("initiative.link_project")}
            variant="pill-md"
          />
        </div>
        {projects?.length === 0 && <p className="text-body-xs-regular text-tertiary">{t("initiative.no_projects")}</p>}
        <ul className="flex flex-col">
          {projects?.map((project) => (
            <LinkedRow
              key={project.id}
              icon={<ProjectsOutline className="size-4 flex-shrink-0 text-tertiary" />}
              label={`${project.name} (${project.identifier})`}
              href={`/${workspaceSlug}/projects/${project.id}/issues`}
              progress={project.progress}
              canUnlink={canLinkIn(project.id)}
              onUnlink={() => unlinkProject(workspaceSlug, initiativeId, project.id)}
            />
          ))}
        </ul>
      </section>

      <section className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-body-md-medium text-primary">{t("common.epics")}</h3>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t("initiative.link_epic")}
            onClick={() => setIsLinkEpicOpen(true)}
          />
        </div>
        {epics?.length === 0 && <p className="text-body-xs-regular text-tertiary">{t("initiative.no_epics")}</p>}
        <ul className="flex flex-col">
          {epics?.map((epic) => (
            <LinkedRow
              key={epic.id}
              icon={<EpicOutline className="size-4 flex-shrink-0 text-tertiary" />}
              label={`${epic.project_identifier}-${epic.sequence_id} ${epic.name}`}
              href={`/${workspaceSlug}/browse/${epic.project_identifier}-${epic.sequence_id}`}
              progress={epic.progress}
              canUnlink={canLinkIn(epic.project_id)}
              onUnlink={() => unlinkEpic(workspaceSlug, initiativeId, epic.id)}
            />
          ))}
        </ul>
      </section>

      <InitiativeFormModal
        isOpen={isEditOpen}
        initiative={initiative}
        onClose={() => setIsEditOpen(false)}
        onSubmit={async (payload) => {
          await updateInitiative(workspaceSlug, initiativeId, payload);
          setToast({ type: "success", title: t("toast.success"), message: t("initiative.saved") });
        }}
      />
      <InitiativeLinkEpicModal
        isOpen={isLinkEpicOpen}
        workspaceSlug={workspaceSlug}
        initiativeId={initiativeId}
        onClose={() => setIsLinkEpicOpen(false)}
      />
      <ConfirmDialog
        isOpen={isDeleteOpen}
        handleClose={() => setIsDeleteOpen(false)}
        handleSubmit={() => void handleDelete()}
        isSubmitting={isDeleting}
        title={t("initiative.delete_title")}
        content={<>{t("initiative.delete_content")}</>}
      />
    </div>
  );
});
