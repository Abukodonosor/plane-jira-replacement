/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { InputField } from "@makeplane/propel/components/input-field";
import { useTranslation } from "@plane/i18n";

type Props = {
  value: string;
  onChange: (value: string) => void;
  hasError: boolean;
  errorMessage?: string;
};
export function WebhookInput(props: Props) {
  const { value, onChange, hasError, errorMessage } = props;
  const { t } = useTranslation();

  return (
    <div className="flex flex-col gap-1.5">
      <InputField
        size="lg"
        orientation="vertical"
        name="payload"
        label={t("workspace_settings.settings.webhooks.modal.payload")}
        required
        type="url"
        onChange={(e) => onChange(e.target.value)}
        value={value}
        autoComplete="off"
        placeholder="https://example.com/post"
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the URL is the first field of the webhook dialog
        autoFocus
        error={hasError ? errorMessage : undefined}
      />
      <p className="text-caption-sm-regular text-tertiary">
        {t("workspace_settings.settings.webhooks.modal.discord_hint")}
      </p>
    </div>
  );
}
