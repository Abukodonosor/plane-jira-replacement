/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
// plane imports
import { EUserPermissions, EUserPermissionsLevel } from "@plane/constants";
import { useTranslation } from "@plane/i18n";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@makeplane/propel/components/menu";
import { MoreHorizontalOutline } from "@makeplane/propel/icons";
import { toSideAndAlign } from "@plane/blocks/common";
import { ContextMenu, getRenderableItems, resolveItemVariant } from "@plane/blocks/context-menu";
// components
import { DeleteIssueModal } from "@/components/issues/delete-issue-modal";
import {
  isNativeQuickActionTrigger,
  quickActionTriggerGuard,
  stopQuickActionPropagation,
  useMenuItemFactory,
} from "@/components/issues/issue-layouts/quick-action-dropdowns/helper";
import type { IQuickActionProps } from "@/components/issues/issue-layouts/list/list-view-types";
// hooks
import { useProject } from "@/hooks/store/use-project";
import { useUserPermissions } from "@/hooks/store/user";

/**
 * Epic row and header actions. Smaller than the work item menu: an epic is not archived, copied or
 * moved into cycles, and it is edited on its own page.
 */
export const EpicQuickActions = observer(function EpicQuickActions(props: IQuickActionProps) {
  const { issue, handleDelete, customActionButton, readOnly = false, placements = "bottom-end", parentRef } = props;
  // router
  const { workspaceSlug } = useParams();
  const { t } = useTranslation();
  // states
  const [deleteModal, setDeleteModal] = useState(false);
  // store hooks
  const { allowPermissions } = useUserPermissions();
  const { getProjectIdentifierById } = useProject();
  // derived values
  const isEditingAllowed =
    allowPermissions(
      [EUserPermissions.ADMIN, EUserPermissions.MEMBER],
      EUserPermissionsLevel.PROJECT,
      workspaceSlug?.toString(),
      issue.project_id ?? undefined
    ) && !readOnly;

  const factory = useMenuItemFactory({
    issue,
    workspaceSlug: workspaceSlug?.toString(),
    projectIdentifier: getProjectIdentifierById(issue.project_id),
    isEditingAllowed,
    isDeletingAllowed: isEditingAllowed,
    setIssueToEdit: () => {},
    setCreateUpdateIssueModal: () => {},
    setDeleteIssueModal: setDeleteModal,
  });
  const menuItems = [
    factory.createOpenInNewTabMenuItem(),
    factory.createCopyLinkMenuItem(),
    factory.createDeleteMenuItem(),
  ];

  return (
    <>
      <DeleteIssueModal
        data={issue}
        isOpen={deleteModal}
        handleClose={() => setDeleteModal(false)}
        onSubmit={handleDelete}
        isEpic
      />
      {parentRef && (
        <ContextMenu parentRef={parentRef} items={menuItems.map((item) => ({ ...item, onClick: item.action }))} />
      )}
      <Menu>
        <MenuTrigger
          {...quickActionTriggerGuard}
          nativeButton={isNativeQuickActionTrigger(customActionButton)}
          aria-label={t("aria_labels.common.more_actions")}
          render={
            customActionButton ?? (
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={t("aria_labels.common.more_actions")}
                icon={<Icon icon={MoreHorizontalOutline} />}
              />
            )
          }
        />
        <MenuContent {...toSideAndAlign(placements)} onClick={stopQuickActionPropagation}>
          {getRenderableItems(menuItems).map((item) => (
            <MenuItem
              key={item.key}
              variant={resolveItemVariant(item)}
              icon={item.icon ? <Icon icon={item.icon} /> : undefined}
              label={item.title ?? ""}
              onClick={() => item.action()}
              disabled={item.disabled}
            />
          ))}
        </MenuContent>
      </Menu>
    </>
  );
});
