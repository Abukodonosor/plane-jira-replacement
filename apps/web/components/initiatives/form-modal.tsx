/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { Dialog, DialogContent } from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { CalendarOutline } from "@makeplane/propel/icons";
import { DateSelect } from "@plane/blocks/property-select";
import { useTranslation } from "@plane/i18n";
import type { TInitiative, TInitiativePayload } from "@plane/types";
import { getDate, renderFormattedPayloadDate } from "@plane/utils";
// hooks
import { useUserProfile } from "@/hooks/store/user";
// local
import { InitiativeLeadSelect } from "./lead-select";

type Props = {
  isOpen: boolean;
  /** Edit this initiative; create a new one when absent. */
  initiative?: TInitiative;
  onClose: () => void;
  onSubmit: (payload: TInitiativePayload) => Promise<void>;
};

type TErrors = { name?: string; dates?: string; form?: string };

const toPayloadDate = (date: Date | null) => (date ? renderFormattedPayloadDate(date) : null);

export const InitiativeFormModal = observer(function InitiativeFormModal(props: Props) {
  const { isOpen, initiative, onClose, onSubmit } = props;
  const { t } = useTranslation();
  const { data: userProfile } = useUserProfile();

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [leadId, setLeadId] = useState<string | null>(null);
  const [startDate, setStartDate] = useState<Date | null>(null);
  const [targetDate, setTargetDate] = useState<Date | null>(null);
  const [errors, setErrors] = useState<TErrors>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setName(initiative?.name ?? "");
    setDescription(initiative?.description ?? "");
    setLeadId(initiative?.lead_id ?? null);
    setStartDate(getDate(initiative?.start_date) ?? null);
    setTargetDate(getDate(initiative?.target_date) ?? null);
    setErrors({});
  }, [isOpen, initiative]);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const found: TErrors = {};
    if (!name.trim()) found.name = t("initiative.error_name");
    if (startDate && targetDate && startDate > targetDate) found.dates = t("initiative.error_dates");
    setErrors(found);
    if (Object.values(found).some(Boolean)) return;

    setIsSubmitting(true);
    try {
      await onSubmit({
        name: name.trim(),
        description: description.trim(),
        lead_id: leadId,
        start_date: toPayloadDate(startDate),
        target_date: toPayloadDate(targetDate),
      });
      onClose();
    } catch (error) {
      const response = error as Record<string, string[] | undefined> | undefined;
      setErrors({
        name: response?.name?.[0],
        dates: response?.target_date?.[0],
        form: response?.name || response?.target_date ? undefined : t("initiative.error_save"),
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  const title = initiative ? t("initiative.edit") : t("initiative.create");

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open && !isSubmitting) onClose();
      }}
    >
      <DialogContent size="md" aria-label={title}>
        <form className="flex min-h-0 flex-1 flex-col" onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
            <h2 className="text-h5-medium text-secondary">{title}</h2>

            <InputField
              size="lg"
              orientation="vertical"
              name="initiative-name"
              label={t("name")}
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t("initiative.name_placeholder")}
              autoComplete="off"
              maxLength={255}
              error={errors.name}
            />

            <TextAreaField
              size="lg"
              name="initiative-description"
              label={t("description")}
              resize="none"
              autoResize
              maxRows={8}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t("initiative.description_placeholder")}
            />

            <div className="flex flex-wrap items-center gap-2">
              <InitiativeLeadSelect value={leadId} onChange={setLeadId} variant="pill-md" />
              <DateSelect
                value={startDate}
                onChange={setStartDate}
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
                onChange={setTargetDate}
                minDate={startDate ?? undefined}
                placeholder={t("target_date")}
                icon={<CalendarOutline />}
                weekStartsOn={userProfile?.start_of_the_week}
                clearable
                clearLabel={t("common.clear")}
                variant="pill-md"
              />
            </div>
            {errors.dates && <p className="text-caption-sm-regular text-danger-primary">{errors.dates}</p>}
            {errors.form && <p className="text-caption-sm-regular text-danger-primary">{errors.form}</p>}
          </div>

          <div className="flex justify-end gap-2 border-t border-subtle p-4">
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              type="button"
              label={t("common.cancel")}
              onClick={onClose}
              disabled={isSubmitting}
            />
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              type="submit"
              label={initiative ? t("common.update") : t("common.create")}
              loading={isSubmitting}
            />
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
});
