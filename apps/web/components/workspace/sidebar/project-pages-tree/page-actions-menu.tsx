/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useRef } from "react";
import { observer } from "mobx-react";
// plane imports
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@makeplane/propel/components/menu";
import {
  AddOutline,
  ArrowDownOutline,
  ArrowUpOutline,
  DeleteOutline,
  EditOutline,
  MoreHorizontalOutline,
} from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
import { getPageName } from "@plane/utils";
// hooks
import type { TPageTreeDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import { requestPageTitleFocus } from "@/hooks/pages/use-page-title-focus-request";
import { useAppRouter } from "@/hooks/use-app-router";
// store
import type { TPageInstance } from "@/store/pages/base-page";

type Props = {
  page: TPageInstance;
  workspaceSlug: string;
  projectId: string;
  activePageId: string | undefined;
  /** given only to people who may arrange the tree */
  dragAndDrop: TPageTreeDragAndDrop | undefined;
  canAddSubpage: boolean;
  onAddSubpage: () => void;
  /** keeps the row's actions visible while the menu is open */
  onOpenChange: (isOpen: boolean) => void;
  /** opens the delete confirmation, which the tree root shows */
  onDelete: () => void;
};

/** what can be done with one page in the sidebar tree; each item follows the server's own rules */
export const SidebarPageActionsMenu = observer(function SidebarPageActionsMenu(props: Props) {
  const {
    page,
    workspaceSlug,
    projectId,
    activePageId,
    dragAndDrop,
    canAddSubpage,
    onAddSubpage,
    onOpenChange,
    onDelete,
  } = props;
  const { t } = useTranslation();
  const router = useAppRouter();
  // after "Rename" the title keeps focus instead of the menu handing it back to its trigger
  const keepFocusOnCloseRef = useRef(false);

  const pageId = page.id;
  if (!pageId) return null;
  const pageName = getPageName(page.name);
  const isActive = !page.archived_at;
  // the title is edited in the page itself, the same rule as editing it there
  const canRename = isActive && page.canCurrentUserEditPage && !page.is_locked;
  // moving uses the same rules as dragging (locked and archived pages stay put)
  const canReorder = !!dragAndDrop && page.canCurrentUserEditPage && !page.is_locked && isActive;
  const canMoveUp = canReorder && !!dragAndDrop?.canMove(pageId, "up");
  const canMoveDown = canReorder && !!dragAndDrop?.canMove(pageId, "down");
  // one confirmed step archives (if needed) and deletes, so both permissions are needed
  const canDelete = page.canCurrentUserArchivePage && page.canCurrentUserDeletePage;

  if (!canAddSubpage && !canRename && !canMoveUp && !canMoveDown && !canDelete) return null;

  const handleRename = () => {
    keepFocusOnCloseRef.current = true;
    requestPageTitleFocus(pageId);
    if (activePageId !== pageId) router.push(`/${workspaceSlug}/projects/${projectId}/pages/${pageId}`);
  };

  return (
    <Menu
      onOpenChange={(isOpen) => {
        if (isOpen) keepFocusOnCloseRef.current = false;
        onOpenChange(isOpen);
      }}
    >
      <MenuTrigger
        render={
          <IconButton
            variant="ghost"
            size="xs"
            showTooltip={false}
            icon={<Icon icon={MoreHorizontalOutline} />}
            aria-label={t("sidebar.page_tree.actions", { page: pageName })}
          />
        }
      />
      <MenuContent side="bottom" align="start" finalFocus={() => !keepFocusOnCloseRef.current}>
        {canAddSubpage && (
          <MenuItem
            icon={<Icon icon={AddOutline} tint="tertiary" />}
            label={t("sidebar.page_tree.add_subpage_short")}
            onClick={onAddSubpage}
          />
        )}
        {canRename && (
          <MenuItem
            icon={<Icon icon={EditOutline} tint="tertiary" />}
            label={t("sidebar.page_tree.rename")}
            onClick={handleRename}
          />
        )}
        {canMoveUp && (
          <MenuItem
            icon={<Icon icon={ArrowUpOutline} tint="tertiary" />}
            label={t("sidebar.page_tree.move_up")}
            onClick={() => dragAndDrop?.move(pageId, "up")}
          />
        )}
        {canMoveDown && (
          <MenuItem
            icon={<Icon icon={ArrowDownOutline} tint="tertiary" />}
            label={t("sidebar.page_tree.move_down")}
            onClick={() => dragAndDrop?.move(pageId, "down")}
          />
        )}
        {canDelete && (
          <>
            <MenuSeparator />
            <MenuItem variant="danger" icon={<Icon icon={DeleteOutline} />} label={t("delete")} onClick={onDelete} />
          </>
        )}
      </MenuContent>
    </Menu>
  );
});
