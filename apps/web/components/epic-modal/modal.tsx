/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import { Controller, useForm } from "react-hook-form";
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
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TIssue } from "@plane/types";
import { EIssuesStoreType } from "@plane/types";
// hooks
import { useIssues } from "@/hooks/store/use-issues";

export interface EpicModalProps {
  data?: Partial<TIssue>;
  isOpen: boolean;
  onClose: () => void;
  beforeFormSubmit?: () => Promise<void>;
  onSubmit?: (res: TIssue) => Promise<void>;
  fetchIssueDetails?: boolean;
  primaryButtonText?: {
    default: string;
    loading: string;
  };
  isProjectSelectionDisabled?: boolean;
}

type TEpicForm = { name: string };

/**
 * Creates an epic from a title (plus any preset properties in `data`, e.g. a list group's state), or
 * renames one when `data.id` is set. Everything else is edited on the epic's page.
 */
export const CreateUpdateEpicModal = observer(function CreateUpdateEpicModal(props: EpicModalProps) {
  const { data, isOpen, onClose, beforeFormSubmit, onSubmit, primaryButtonText } = props;
  // router
  const { workspaceSlug, projectId: routerProjectId } = useParams();
  // store hooks
  const { t } = useTranslation();
  const {
    issues: { createIssue },
  } = useIssues(EIssuesStoreType.EPIC);
  // form
  const {
    control,
    formState: { errors, isSubmitting },
    handleSubmit,
    reset,
  } = useForm<TEpicForm>({ defaultValues: { name: data?.name ?? "" } });
  // derived values
  const projectId = data?.project_id ?? routerProjectId?.toString();
  const isUpdate = !!data?.id;

  useEffect(() => {
    if (isOpen) reset({ name: data?.name ?? "" });
  }, [isOpen, data?.name, reset]);

  const handleFormSubmit = async ({ name }: TEpicForm) => {
    if (!workspaceSlug || !projectId) return;
    await beforeFormSubmit?.();
    try {
      if (isUpdate) {
        await onSubmit?.({ ...data, name } as TIssue);
      } else {
        const { id: _id, ...presets } = data ?? {};
        const epic = await createIssue(workspaceSlug.toString(), projectId, { ...presets, name });
        setToast({ type: "success", title: t("common.success"), message: t("epic.create.success") });
        if (epic) await onSubmit?.(epic);
      }
      onClose();
    } catch (error) {
      const message = (error as { error?: string } | undefined)?.error;
      setToast({ type: "error", title: t("common.error.label"), message: message ?? t("common.error.message") });
    }
  };

  const submitLabel = isUpdate
    ? isSubmitting
      ? (primaryButtonText?.loading ?? t("common.updating"))
      : (primaryButtonText?.default ?? t("common.update"))
    : isSubmitting
      ? (primaryButtonText?.loading ?? t("common.creating"))
      : (primaryButtonText?.default ?? t("common.create"));

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent size="md">
        <form onSubmit={handleSubmit(handleFormSubmit)} className="flex min-h-0 flex-1 flex-col">
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{isUpdate ? t("common.update") : t("epic.new")}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody tabIndex={0}>
              <Controller
                control={control}
                name="name"
                rules={{
                  required: t("epic.title.required"),
                  maxLength: { value: 255, message: t("title_should_be_less_than_255_characters") },
                  validate: (value) => value.trim() !== "" || t("epic.title.required"),
                }}
                render={({ field: { value, onChange, ref } }) => (
                  <InputField
                    type="text"
                    size="2xl"
                    orientation="vertical"
                    value={value}
                    onChange={onChange}
                    ref={ref}
                    error={errors.name?.message}
                    placeholder={t("epic.title.label")}
                    aria-label={t("epic.title.label")}
                  />
                )}
              />
            </DialogBody>
          </DialogMain>
          <DialogActions>
            <Button variant="secondary" size="sm" stretch="auto" label={t("common.cancel")} onClick={onClose} />
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              type="submit"
              label={submitLabel}
              loading={isSubmitting}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
});
