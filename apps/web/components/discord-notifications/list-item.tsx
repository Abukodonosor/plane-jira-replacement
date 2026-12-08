/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { Switch } from "@makeplane/propel/components/switch";
import { useTranslation } from "@plane/i18n";
import type { TDiscordWebhook } from "@plane/types";
import { calculateTimeAgo } from "@plane/utils";
// hooks
import { useProject } from "@/hooks/store/use-project";
// local
import { DISCORD_EVENT_GROUPS, DISCORD_I18N } from "./constants";

type Props = {
  webhook: TDiscordWebhook;
  onEdit: () => void;
  onDelete: () => void;
  onToggle: (isActive: boolean) => Promise<void>;
  onSendTest: () => Promise<void>;
};

export const DiscordWebhookListItem = observer(function DiscordWebhookListItem(props: Props) {
  const { webhook, onEdit, onDelete, onToggle, onSendTest } = props;
  const { t } = useTranslation();
  const { getProjectById } = useProject();
  const [isTesting, setIsTesting] = useState(false);
  const [isToggling, setIsToggling] = useState(false);

  const projectNames = webhook.all_projects
    ? t(`${DISCORD_I18N}.all_projects`)
    : webhook.projects
        .map((id) => getProjectById(id)?.name)
        .filter(Boolean)
        .join(", ");
  const enabledEvents = DISCORD_EVENT_GROUPS.flatMap((group) => group.events)
    .filter((event) => webhook[event.key])
    .map((event) => t(event.labelKey))
    .join(", ");

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-subtle bg-surface-1 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-body-sm-medium text-primary">{webhook.name}</span>
            {!webhook.is_active && <Badge size="sm" variant="neutral" label={t(`${DISCORD_I18N}.paused`)} />}
          </div>
          <span className="font-mono truncate text-caption-sm-regular text-tertiary">{webhook.url_hint}</span>
        </div>
        <div className="flex items-center gap-2">
          <Switch
            size="sm"
            checked={webhook.is_active}
            disabled={isToggling}
            aria-label={t(`${DISCORD_I18N}.enabled`)}
            onCheckedChange={(checked) => {
              setIsToggling(true);
              void onToggle(checked).finally(() => setIsToggling(false));
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t(`${DISCORD_I18N}.send_test`)}
            loading={isTesting}
            onClick={() => {
              setIsTesting(true);
              void onSendTest().finally(() => setIsTesting(false));
            }}
          />
          <Button variant="ghost" size="sm" stretch="auto" label={t("common.edit")} onClick={onEdit} />
          <Button variant="ghost" size="sm" stretch="auto" label={t("common.delete")} onClick={onDelete} />
        </div>
      </div>

      <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-body-xs-regular sm:grid-cols-[max-content_1fr]">
        <dt className="text-tertiary">{t("common.projects")}</dt>
        <dd className="text-secondary">{projectNames || "—"}</dd>
        <dt className="text-tertiary">{t(`${DISCORD_I18N}.events`)}</dt>
        <dd className="text-secondary">{enabledEvents || "—"}</dd>
        <dt className="text-tertiary">{t(`${DISCORD_I18N}.last_delivery`)}</dt>
        <dd className="flex flex-col gap-1">
          {webhook.last_delivery_at ? (
            <span className="flex items-center gap-2">
              <Badge
                size="sm"
                variant={webhook.last_delivery_status === "success" ? "success" : "danger"}
                label={
                  webhook.last_delivery_status === "success"
                    ? t(`${DISCORD_I18N}.delivered`)
                    : t(`${DISCORD_I18N}.failed`)
                }
              />
              <span className="text-tertiary">{calculateTimeAgo(webhook.last_delivery_at)}</span>
            </span>
          ) : (
            <span className="text-tertiary">{t(`${DISCORD_I18N}.no_deliveries`)}</span>
          )}
          {webhook.last_delivery_status === "failed" && webhook.last_delivery_error && (
            <span className="break-words text-danger-primary">{webhook.last_delivery_error}</span>
          )}
        </dd>
      </dl>
    </div>
  );
});
