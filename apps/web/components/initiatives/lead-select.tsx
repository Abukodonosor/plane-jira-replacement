/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
import type { MemberSelectVariant } from "@plane/blocks/property-select";
import { EUserPermissions } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
// components
import { MemberSelect } from "@/components/dropdowns/member/member-select";
// hooks
import { useMember } from "@/hooks/store/use-member";

type Props = {
  value: string | null;
  onChange: (leadId: string | null) => void;
  variant: MemberSelectVariant;
  disabled?: boolean;
};

/** Workspace admins and members only: guests cannot see initiatives, so they cannot lead one. */
export const InitiativeLeadSelect = observer(function InitiativeLeadSelect(props: Props) {
  const { value, onChange, variant, disabled } = props;
  const { workspaceSlug } = useParams();
  const { t } = useTranslation();
  const {
    workspace: { getWorkspaceMemberIds, getWorkspaceMemberDetails },
  } = useMember();

  const slug = workspaceSlug?.toString() ?? "";
  const memberIds = getWorkspaceMemberIds(slug);
  const candidateIds = useMemo(
    () => memberIds.filter((id) => (getWorkspaceMemberDetails(id)?.role ?? 0) >= EUserPermissions.MEMBER),
    [memberIds, getWorkspaceMemberDetails]
  );

  return (
    <MemberSelect
      value={value}
      onChange={(id) => onChange(id || null)}
      memberIds={candidateIds}
      multiple={false}
      clearable
      clearLabel={t("workspace_projects.card.no_lead")}
      placeholder={t("lead")}
      variant={variant}
      disabled={disabled}
    />
  );
});
