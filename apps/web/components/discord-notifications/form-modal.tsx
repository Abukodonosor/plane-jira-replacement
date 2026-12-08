/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { Dialog, DialogContent } from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { Switch } from "@makeplane/propel/components/switch";
import { useTranslation } from "@plane/i18n";
import type { TDiscordWebhook, TDiscordWebhookEvent, TDiscordWebhookPayload } from "@plane/types";
import { isDiscordWebhookUrl, parseDiscordWebhookErrors } from "@plane/utils";
import type { TDiscordWebhookFormErrors } from "@plane/utils";
// hooks
import { useProject } from "@/hooks/store/use-project";
// local
import { DISCORD_EVENT_GROUPS, DISCORD_EVENT_KEYS, DISCORD_I18N } from "./constants";

type Props = {
  isOpen: boolean;
  /** Edit this webhook; create a new one when absent. */
  webhook?: TDiscordWebhook;
  onClose: () => void;
  onSubmit: (payload: TDiscordWebhookPayload) => Promise<void>;
};

export const DiscordWebhookFormModal = observer(function DiscordWebhookFormModal(props: Props) {
  const { isOpen, webhook, onClose, onSubmit } = props;
  const { t } = useTranslation();
  const { workspaceProjectIds, getProjectById } = useProject();

  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [allProjects, setAllProjects] = useState(true);
  const [projects, setProjects] = useState<string[]>([]);
  const [events, setEvents] = useState<Record<TDiscordWebhookEvent, boolean>>(
    () => Object.fromEntries(DISCORD_EVENT_KEYS.map((key) => [key, true])) as Record<TDiscordWebhookEvent, boolean>
  );
  const [errors, setErrors] = useState<TDiscordWebhookFormErrors>({});
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setName(webhook?.name ?? "");
    setUrl("");
    setIsActive(webhook?.is_active ?? true);
    setAllProjects(webhook?.all_projects ?? true);
    setProjects(webhook?.projects ?? []);
    setEvents(
      Object.fromEntries(DISCORD_EVENT_KEYS.map((key) => [key, webhook ? webhook[key] : true])) as Record<
        TDiscordWebhookEvent,
        boolean
      >
    );
    setErrors({});
  }, [isOpen, webhook]);

  const validate = (): TDiscordWebhookFormErrors => {
    const found: TDiscordWebhookFormErrors = {};
    if (!name.trim()) found.name = t(`${DISCORD_I18N}.error_name`);
    const trimmed = url.trim();
    if (!webhook && !trimmed) found.url = t(`${DISCORD_I18N}.error_url`);
    else if (trimmed && !isDiscordWebhookUrl(trimmed)) found.url = t(`${DISCORD_I18N}.error_url`);
    if (!allProjects && projects.length === 0) found.projects = t(`${DISCORD_I18N}.error_projects`);
    if (!DISCORD_EVENT_KEYS.some((key) => events[key])) found.events = t(`${DISCORD_I18N}.error_events`);
    return found;
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const found = validate();
    setErrors(found);
    if (Object.values(found).some(Boolean)) return;
    const payload: TDiscordWebhookPayload = {
      name: name.trim(),
      is_active: isActive,
      all_projects: allProjects,
      projects: allProjects ? [] : projects,
      ...events,
    };
    // The URL is write-only: send it only when it is new or replaced.
    if (url.trim()) payload.url = url.trim();
    setIsSubmitting(true);
    try {
      await onSubmit(payload);
      onClose();
    } catch (error) {
      const parsed = parseDiscordWebhookErrors(error);
      setErrors(Object.keys(parsed).length > 0 ? parsed : { form: t(`${DISCORD_I18N}.error_save`) });
    } finally {
      setIsSubmitting(false);
    }
  };

  const toggleProject = (projectId: string, checked: boolean) =>
    setProjects((current) => (checked ? [...current, projectId] : current.filter((id) => id !== projectId)));

  const title = webhook ? t(`${DISCORD_I18N}.edit`) : t(`${DISCORD_I18N}.add`);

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
              name="discord-webhook-name"
              label={t("common.name")}
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t(`${DISCORD_I18N}.name_placeholder`)}
              autoComplete="off"
              error={errors.name}
            />

            <div className="flex flex-col gap-1.5">
              <InputField
                size="lg"
                orientation="vertical"
                name="discord-webhook-url"
                label={t(`${DISCORD_I18N}.url`)}
                required={!webhook}
                type="password"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder={webhook ? webhook.url_hint : "https://discord.com/api/webhooks/…"}
                autoComplete="off"
                error={errors.url}
              />
              <p className="text-caption-sm-regular text-tertiary">
                {webhook ? t(`${DISCORD_I18N}.url_keep`, { url: webhook.url_hint }) : t(`${DISCORD_I18N}.url_help`)}
              </p>
            </div>

            <div className="flex items-center gap-6">
              <span className="text-body-xs-medium">{t(`${DISCORD_I18N}.enabled`)}</span>
              <Switch
                size="sm"
                checked={isActive}
                onCheckedChange={setIsActive}
                aria-label={t(`${DISCORD_I18N}.enabled`)}
              />
            </div>

            <fieldset className="flex flex-col gap-3">
              <legend className="mb-2 text-body-sm-medium">{t("common.projects")}</legend>
              <CheckboxField
                size="md"
                name="discord-all-projects"
                label={t(`${DISCORD_I18N}.all_projects`)}
                checked={allProjects}
                onCheckedChange={(checked) => setAllProjects(checked === true)}
              />
              {!allProjects && (
                <div className="ml-6 flex max-h-48 flex-col gap-2 overflow-y-auto">
                  {(workspaceProjectIds ?? []).map((projectId) => {
                    const project = getProjectById(projectId);
                    if (!project) return null;
                    return (
                      <CheckboxField
                        size="md"
                        key={projectId}
                        name={`discord-project-${projectId}`}
                        label={project.name}
                        checked={projects.includes(projectId)}
                        onCheckedChange={(checked) => toggleProject(projectId, checked === true)}
                      />
                    );
                  })}
                </div>
              )}
              {errors.projects && <p className="text-caption-sm-regular text-danger-primary">{errors.projects}</p>}
            </fieldset>

            <fieldset className="flex flex-col gap-4">
              <legend className="mb-2 text-body-sm-medium">{t(`${DISCORD_I18N}.events`)}</legend>
              {DISCORD_EVENT_GROUPS.map((group) => (
                <div key={group.labelKey} className="flex flex-col gap-2">
                  <span className="text-body-xs-medium text-tertiary">{t(group.labelKey)}</span>
                  {group.events.map((item) => (
                    <CheckboxField
                      size="md"
                      key={item.key}
                      name={item.key}
                      label={t(item.labelKey)}
                      checked={events[item.key]}
                      onCheckedChange={(checked) =>
                        setEvents((current) => ({ ...current, [item.key]: checked === true }))
                      }
                    />
                  ))}
                </div>
              ))}
              {errors.events && <p className="text-caption-sm-regular text-danger-primary">{errors.events}</p>}
            </fieldset>

            {errors.form && <p className="text-body-xs-regular text-danger-primary">{errors.form}</p>}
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
              label={webhook ? t("common.update") : t("common.create")}
              loading={isSubmitting}
            />
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
});
