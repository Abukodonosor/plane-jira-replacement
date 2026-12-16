/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useMemo, useState } from "react";
import { sortBy } from "lodash-es";
import { observer } from "mobx-react";
import { SearchOutline } from "@makeplane/propel/icons";
// plane imports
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
import { Icon } from "@makeplane/propel/components/icon";
import { Input, InputGroup } from "@makeplane/propel/components/input";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TIssueMoveResult, TMoveKind, TMovePreview, TMoveTargetProject, TPageMoveResult } from "@plane/types";
import { getMoveErrorTranslationKey } from "@plane/utils";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
// services
import type { TMoveError } from "@/services/move.service";
import { MoveService } from "@/services/move.service";
// local
import { MovePreview } from "./move-preview";

const moveService = new MoveService();

type Props<K extends TMoveKind> = {
  kind: K;
  isOpen: boolean;
  onClose: () => void;
  workspaceSlug: string;
  projectId: string;
  entityId: string;
  /** Pages may go to a project in another workspace; work items never leave theirs. */
  allowOtherWorkspaces?: boolean;
  onMoved: (result: K extends "issue" ? TIssueMoveResult : TPageMoveResult, preview: TMovePreview) => void;
};

export const MoveToModal = observer(function MoveToModal<K extends TMoveKind>(props: Props<K>) {
  const { kind, isOpen, onClose, workspaceSlug, projectId, entityId, allowOtherWorkspaces = false, onMoved } = props;
  const { t } = useTranslation();
  const { workspaces } = useWorkspace();
  // states
  const [targetWorkspaceSlug, setTargetWorkspaceSlug] = useState(workspaceSlug);
  const [projects, setProjects] = useState<TMoveTargetProject[] | undefined>(undefined);
  const [searchQuery, setSearchQuery] = useState("");
  const [target, setTarget] = useState<TMoveTargetProject | null>(null);
  const [preview, setPreview] = useState<TMovePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isMoving, setIsMoving] = useState(false);

  const errorMessage = (err: TMoveError | undefined) => t(getMoveErrorTranslationKey(err?.code));

  // The list is what the server would accept; the move checks it again on both ends.
  useEffect(() => {
    if (!isOpen || !targetWorkspaceSlug) return;
    let cancelled = false;
    setProjects(undefined);
    setError(null);
    moveService
      .targets(targetWorkspaceSlug)
      .then((list) => !cancelled && setProjects(list.filter((project) => project.id !== projectId)))
      .catch((err: TMoveError) => {
        if (cancelled) return;
        setProjects([]);
        setError(errorMessage(err));
      });
    return () => {
      cancelled = true;
    };
    // oxlint-disable-next-line eslint-plugin-react-hooks/exhaustive-deps
  }, [isOpen, targetWorkspaceSlug, projectId]);

  // Workspaces the user belongs to, current one first; the server decides which projects in them qualify.
  const workspaceOptions = useMemo(() => {
    if (!allowOtherWorkspaces) return [];
    const list = Object.values(workspaces ?? {});
    return [
      ...list.filter((workspace) => workspace.slug === workspaceSlug),
      ...sortBy(
        list.filter((workspace) => workspace.slug !== workspaceSlug),
        (workspace) => workspace.name.toLowerCase()
      ),
    ];
  }, [allowOtherWorkspaces, workspaces, workspaceSlug]);

  const loadPreview = async (project: TMoveTargetProject) => {
    setTarget(project);
    setPreview(null);
    setError(null);
    try {
      const data = await moveService.preview(kind, workspaceSlug, projectId, entityId, {
        target_workspace_slug: targetWorkspaceSlug,
        target_project_id: project.id,
      });
      setPreview(data);
    } catch (err) {
      setError(errorMessage(err as TMoveError));
    }
  };

  const visibleProjects = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return (projects ?? []).filter(
      (project) => project.name.toLowerCase().includes(query) || project.identifier.toLowerCase().includes(query)
    );
  }, [projects, searchQuery]);

  const handleClose = () => {
    setTargetWorkspaceSlug(workspaceSlug);
    setSearchQuery("");
    setTarget(null);
    setPreview(null);
    setError(null);
    setIsMoving(false);
    onClose();
  };

  const handleMove = async () => {
    if (!preview || !target) return;
    setIsMoving(true);
    try {
      const result = await moveService.move(kind, workspaceSlug, projectId, entityId, {
        target_workspace_slug: preview.target.workspace_slug,
        target_project_id: preview.target.project_id,
        fingerprint: preview.fingerprint,
      });
      setToast({
        type: "success",
        title: t("move.toasts.success_title"),
        message:
          kind === "issue"
            ? t("move.toasts.success_issue", { key: (result as TIssueMoveResult).key })
            : t("move.toasts.success_page", { project: preview.target.project_name }),
      });
      onMoved(result as K extends "issue" ? TIssueMoveResult : TPageMoveResult, preview);
      handleClose();
    } catch (err) {
      const moveError = err as TMoveError;
      setIsMoving(false);
      if (moveError?.status === 409) {
        // The plan changed under us: show the new one instead of moving blind.
        setToast({ type: "warning", title: t("move.toasts.error_title"), message: errorMessage(moveError) });
        await loadPreview(target);
        return;
      }
      setToast({ type: "error", title: t("move.toasts.error_title"), message: errorMessage(moveError) });
    }
  };

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) handleClose();
      }}
    >
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{t(`move.title.${kind}`)}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            {!target ? (
              <>
                {workspaceOptions.length > 1 && (
                  <div className="mb-3 flex flex-col gap-1">
                    <p className="text-body-xs-regular text-secondary">{t("move.choose_workspace")}</p>
                    <ul className="flex flex-wrap gap-1" aria-label={t("move.choose_workspace")}>
                      {workspaceOptions.map((workspace) => (
                        <li key={workspace.id}>
                          <button
                            type="button"
                            aria-pressed={workspace.slug === targetWorkspaceSlug}
                            className="rounded-md border border-subtle px-2 py-1 text-body-xs-medium hover:bg-layer-transparent-hover aria-pressed:bg-layer-transparent-active"
                            onClick={() => {
                              setSearchQuery("");
                              setTargetWorkspaceSlug(workspace.slug);
                            }}
                          >
                            {workspace.name}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <p className="mb-2 text-body-xs-regular text-secondary">{t("move.choose_project")}</p>
                <InputGroup size="lg">
                  <Icon icon={SearchOutline} tint="tertiary" />
                  <Input
                    size="lg"
                    aria-label={t("move.search_projects")}
                    placeholder={t("move.search_projects")}
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </InputGroup>
                <ul className="mt-3 flex max-h-80 flex-col overflow-y-auto" aria-label={t("move.choose_project")}>
                  {projects !== undefined && visibleProjects.length === 0 && (
                    <li className="px-2 py-3 text-body-xs-regular text-tertiary">{error ?? t("move.no_projects")}</li>
                  )}
                  {visibleProjects.map((project) => (
                    <li key={project.id}>
                      <button
                        type="button"
                        className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-body-xs-medium hover:bg-layer-transparent-hover"
                        onClick={() => void loadPreview(project)}
                      >
                        <span className="w-14 shrink-0 truncate text-tertiary">{project.identifier}</span>
                        <span className="truncate">{project.name}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <div className="flex flex-col gap-3">
                {error ? (
                  <p className="text-body-xs-regular text-danger-primary" role="alert">
                    {error}
                  </p>
                ) : preview ? (
                  <MovePreview preview={preview} />
                ) : (
                  <p className="text-body-xs-regular text-tertiary" aria-live="polite">
                    {t("move.preview.loading")}
                  </p>
                )}
              </div>
            )}
          </DialogBody>
        </DialogMain>
        <DialogActions>
          {target && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label={t("move.change_project")}
              disabled={isMoving}
              onClick={() => {
                setTarget(null);
                setPreview(null);
                setError(null);
              }}
            />
          )}
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t("common.cancel")}
            disabled={isMoving}
            onClick={handleClose}
          />
          {target && (
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label={isMoving ? t("move.submitting") : t("move.submit")}
              disabled={!preview || !!error || isMoving}
              onClick={() => void handleMove()}
            />
          )}
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
});
