/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useRef, useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { AddOutline, ChevronRightOutline, LockedOutline, PagesOutline } from "@makeplane/propel/icons";
// plane imports
import { useTranslation } from "@plane/i18n";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { ListItem, ListItemLabel } from "@makeplane/propel/components/list";
import { ListItemLink } from "@makeplane/propel/elements/list";
import { DragHandle, DropIndicator } from "@plane/blocks/common";
import { Logo } from "@plane/blocks/emoji-icon-picker";
import { EPageAccess } from "@plane/constants";
import type { TPageTree } from "@plane/utils";
import { cn, getPageName } from "@plane/utils";
// hooks
import { useCreateSidebarPage } from "@/hooks/pages/use-create-sidebar-page";
import type { TPageTreeDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import { usePageTreeRowDragAndDrop } from "@/hooks/pages/use-page-tree-drag-and-drop";
import type { TSidebarPageTreeExpansion } from "@/hooks/pages/use-sidebar-page-tree-expansion";
import { EPageStoreType, usePage } from "@/hooks/store";
// local imports
import { SidebarPageActionsMenu } from "./page-actions-menu";

const INDENT_PER_LEVEL_PX = 12;

type Props = {
  workspaceSlug: string;
  projectId: string;
  pageId: string;
  childIdsByParentId: TPageTree["childIdsByParentId"];
  depth: number;
  isLastInGroup: boolean;
  activePageId: string | undefined;
  expansion: TSidebarPageTreeExpansion;
  dragAndDrop: TPageTreeDragAndDrop | undefined;
  onNavigate: () => void;
  onDeletePage: (pageId: string) => void;
};

export const SidebarPageTreeNode = observer(function SidebarPageTreeNode(props: Props) {
  const {
    workspaceSlug,
    projectId,
    pageId,
    childIdsByParentId,
    depth,
    isLastInGroup,
    activePageId,
    expansion,
    dragAndDrop,
    onNavigate,
    onDeletePage,
  } = props;
  const { t } = useTranslation();
  // refs
  const rowRef = useRef<HTMLDivElement | null>(null);
  const dragHandleRef = useRef<HTMLButtonElement | null>(null);
  // store
  const page = usePage({ pageId, storeType: EPageStoreType.PROJECT });
  const createPage = useCreateSidebarPage(workspaceSlug, projectId);
  // states
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  // derived values
  const childIds = childIdsByParentId[pageId] ?? [];
  const isExpanded = expansion.isExpanded(pageId);
  const isActive = activePageId === pageId;
  const canDrag = !!dragAndDrop && !!page?.canCurrentUserEditPage && !page.is_locked && !page.archived_at;
  const pageName = getPageName(page?.name);
  // dragAndDrop is only given to people who may create and arrange pages
  const canAddSubpage = !!dragAndDrop && !!page?.canCurrentUserEditPage && !page.archived_at;

  const handleNested = useCallback(() => expansion.setExpanded(pageId, true), [expansion, pageId]);
  const { isDragging, instruction } = usePageTreeRowDragAndDrop({
    rowRef,
    dragHandleRef,
    pageId,
    depth,
    indentPerLevel: INDENT_PER_LEVEL_PX,
    isLastInGroup,
    hasOpenChildren: isExpanded && childIds.length > 0,
    canDrag,
    dragAndDrop,
    onNested: handleNested,
  });

  if (!page) return null;
  // a subpage starts with its parent's access, so a private branch stays private
  const handleAddSubpage = () => {
    expansion.setExpanded(pageId, true);
    createPage({ parent: pageId, access: page.access });
  };
  const href = `/${workspaceSlug}/projects/${projectId}/pages/${pageId}`;

  return (
    <>
      <div
        ref={rowRef}
        data-sidebar-page-id={pageId}
        // offscreen rows skip layout and paint, so trees with hundreds of pages stay smooth
        className={cn("group/sidebar-page relative [contain-intrinsic-size:auto_32px] [content-visibility:auto]", {
          "opacity-50": isDragging,
          "rounded-lg outline-2 -outline-offset-2 outline-accent-strong outline-solid":
            instruction?.type === "make-child",
        })}
        style={{ paddingLeft: depth * INDENT_PER_LEVEL_PX }}
      >
        <DropIndicator classNames="absolute top-0 z-[2]" isVisible={instruction?.type === "reorder-above"} />
        <ListItem density="compact">
          {childIds.length > 0 ? (
            // only opens and closes the branch; the name is what opens the page
            <IconButton
              variant="ghost"
              size="xs"
              icon={
                <ChevronRightOutline className={cn("size-3.5 transition-transform", { "rotate-90": isExpanded })} />
              }
              onClick={() => expansion.setExpanded(pageId, !isExpanded)}
              aria-expanded={isExpanded}
              aria-label={t("sidebar.page_tree.subpages", { page: pageName })}
            />
          ) : (
            <span aria-hidden className="size-5 shrink-0" />
          )}
          <ListItemLink
            href={href}
            render={<Link href={href} />}
            onClick={onNavigate}
            aria-current={isActive ? "page" : undefined}
          >
            {page.logo_props?.in_use ? (
              <Logo logo={page.logo_props} size={14} type="lucide" />
            ) : (
              <PagesOutline className="size-3.5 flex-shrink-0" />
            )}
            <ListItemLabel>{pageName}</ListItemLabel>
            {page.access === EPageAccess.PRIVATE && <LockedOutline className="size-3 flex-shrink-0 text-tertiary" />}
          </ListItemLink>
          {dragAndDrop && canDrag && (
            // outside the link: a link would start its own native drag instead
            <span className="absolute top-1/2 right-12 z-[3] -translate-y-1/2 opacity-0 group-hover/sidebar-page:opacity-100 focus-within:opacity-100">
              <DragHandle ref={dragHandleRef} />
            </span>
          )}
          <span
            className={cn("flex items-center opacity-0 group-hover/sidebar-page:opacity-100 focus-within:opacity-100", {
              "opacity-100": isMenuOpen,
            })}
          >
            {canAddSubpage && (
              <IconButton
                variant="ghost"
                size="xs"
                icon={<AddOutline className="size-3.5" />}
                onClick={handleAddSubpage}
                aria-label={t("sidebar.page_tree.add_subpage", { page: pageName })}
              />
            )}
            <SidebarPageActionsMenu
              page={page}
              workspaceSlug={workspaceSlug}
              projectId={projectId}
              activePageId={activePageId}
              dragAndDrop={dragAndDrop}
              canAddSubpage={canAddSubpage}
              onAddSubpage={handleAddSubpage}
              onOpenChange={setIsMenuOpen}
              onDelete={() => onDeletePage(pageId)}
            />
          </span>
        </ListItem>
        <DropIndicator classNames="absolute bottom-0 z-[2]" isVisible={instruction?.type === "reorder-below"} />
      </div>
      {isExpanded &&
        childIds.map((childId, index) => (
          <SidebarPageTreeNode
            key={childId}
            {...props}
            pageId={childId}
            depth={depth + 1}
            isLastInGroup={index === childIds.length - 1}
          />
        ))}
    </>
  );
});
