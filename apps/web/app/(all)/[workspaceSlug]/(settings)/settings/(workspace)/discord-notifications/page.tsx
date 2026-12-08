/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
// plane imports
import { Button } from "@makeplane/propel/components/button";
import { ConfirmDialog } from "@plane/blocks/dialog";
import { EmptyStateCompact } from "@plane/blocks/empty-state";
import { setToast } from "@plane/blocks/toast";
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import type { TDiscordWebhook, TDiscordWebhookPayload } from "@plane/types";
// components
import { NotAuthorizedView } from "@/components/auth-screens/not-authorized-view";
import { PageHead } from "@/components/core/page-title";
import { DISCORD_I18N, DiscordWebhookFormModal, DiscordWebhookListItem } from "@/components/discord-notifications";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsHeading } from "@/components/settings/heading";
import { WebhookSettingsLoader } from "@/components/ui/loader/settings/web-hook";
// hooks
import { useWorkspace } from "@/hooks/store/use-workspace";
import { useUserPermissions } from "@/hooks/store/user";
// services
import { DiscordWebhookService } from "@/services/discord-webhook.service";
// local imports
import type { Route } from "./+types/page";
import { DiscordNotificationsSettingsHeader } from "./header";

const discordWebhookService = new DiscordWebhookService();

function DiscordNotificationsPage({ params }: Route.ComponentProps) {
  const { workspaceSlug } = params;
  const { t } = useTranslation();
  const { workspaceUserInfo, allowPermissions } = useUserPermissions();
  const { currentWorkspace } = useWorkspace();
  const isAdmin = allowPermissions([EUserPermissions.ADMIN], EUserPermissionsLevel.WORKSPACE);

  const [formTarget, setFormTarget] = useState<TDiscordWebhook | "new" | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<TDiscordWebhook | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const { data: webhooks, mutate } = useSWR(
    isAdmin ? `DISCORD_WEBHOOKS_${workspaceSlug}` : null,
    isAdmin ? () => discordWebhookService.list(workspaceSlug) : null
  );

  if (workspaceUserInfo && !isAdmin) return <NotAuthorizedView section="settings" className="h-auto" />;
  if (!webhooks) return <WebhookSettingsLoader />;

  const replace = (updated: TDiscordWebhook) =>
    mutate((current) => (current ?? []).map((item) => (item.id === updated.id ? updated : item)), false);

  const handleSubmit = async (payload: TDiscordWebhookPayload) => {
    if (formTarget && formTarget !== "new") {
      await replace(await discordWebhookService.update(workspaceSlug, formTarget.id, payload));
    } else {
      const created = await discordWebhookService.create(workspaceSlug, payload);
      await mutate((current) => [created, ...(current ?? [])], false);
    }
    setToast({ type: "success", title: t("toast.success"), message: t(`${DISCORD_I18N}.saved`) });
  };

  const handleToggle = async (webhook: TDiscordWebhook, isActive: boolean) => {
    try {
      await replace(await discordWebhookService.update(workspaceSlug, webhook.id, { is_active: isActive }));
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t(`${DISCORD_I18N}.error_save`) });
    }
  };

  const handleSendTest = async (webhook: TDiscordWebhook) => {
    try {
      const result = await discordWebhookService.sendTest(workspaceSlug, webhook.id);
      await replace({
        ...webhook,
        last_delivery_at: result.last_delivery_at,
        last_delivery_status: result.last_delivery_status,
        last_delivery_error: result.last_delivery_error,
      });
      setToast(
        result.ok
          ? { type: "success", title: t("toast.success"), message: t(`${DISCORD_I18N}.test_sent`) }
          : { type: "error", title: t("toast.error"), message: result.error || t(`${DISCORD_I18N}.test_failed`) }
      );
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t(`${DISCORD_I18N}.test_failed`) });
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      await discordWebhookService.remove(workspaceSlug, deleteTarget.id);
      await mutate((current) => (current ?? []).filter((item) => item.id !== deleteTarget.id), false);
      setToast({ type: "success", title: t("toast.success"), message: t(`${DISCORD_I18N}.deleted`) });
      setDeleteTarget(null);
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t(`${DISCORD_I18N}.error_save`) });
    } finally {
      setIsDeleting(false);
    }
  };

  const pageTitle = currentWorkspace?.name ? `${currentWorkspace.name} - ${t(`${DISCORD_I18N}.title`)}` : undefined;

  return (
    <SettingsContentWrapper header={<DiscordNotificationsSettingsHeader />}>
      <PageHead title={pageTitle} />
      <DiscordWebhookFormModal
        isOpen={formTarget !== null}
        webhook={formTarget && formTarget !== "new" ? formTarget : undefined}
        onClose={() => setFormTarget(null)}
        onSubmit={handleSubmit}
      />
      <ConfirmDialog
        isOpen={deleteTarget !== null}
        handleClose={() => setDeleteTarget(null)}
        handleSubmit={() => void handleDelete()}
        isSubmitting={isDeleting}
        title={t(`${DISCORD_I18N}.delete_title`)}
        content={<>{t(`${DISCORD_I18N}.delete_content`)}</>}
      />
      <div className="w-full">
        <SettingsHeading
          title={t(`${DISCORD_I18N}.title`)}
          description={t(`${DISCORD_I18N}.description`)}
          control={
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              label={t(`${DISCORD_I18N}.add`)}
              onClick={() => setFormTarget("new")}
            />
          }
        />
        {webhooks.length > 0 ? (
          <div className="mt-4 flex flex-col gap-3">
            {webhooks.map((webhook) => (
              <DiscordWebhookListItem
                key={webhook.id}
                webhook={webhook}
                onEdit={() => setFormTarget(webhook)}
                onDelete={() => setDeleteTarget(webhook)}
                onToggle={(isActive) => handleToggle(webhook, isActive)}
                onSendTest={() => handleSendTest(webhook)}
              />
            ))}
          </div>
        ) : (
          <div className="mt-4">
            <EmptyStateCompact
              assetKey="webhook"
              title={t(`${DISCORD_I18N}.empty_title`)}
              description={t(`${DISCORD_I18N}.description`)}
              actions={[{ label: t(`${DISCORD_I18N}.add`), onClick: () => setFormTarget("new") }]}
              align="center"
              rootClassName="rounded-lg border border-subtle bg-surface-1 py-10"
            />
          </div>
        )}
      </div>
    </SettingsContentWrapper>
  );
}

export default observer(DiscordNotificationsPage);
