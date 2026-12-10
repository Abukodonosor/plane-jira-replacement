/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { sortBy } from "lodash-es";
// plane imports
import type {
  TPage,
  TPageFilterProps,
  TPageFiltersSortBy,
  TPageFiltersSortKey,
  TPageNavigationTabs,
} from "@plane/types";
// local imports
import { getDate } from "./datetime";
import { satisfiesDateFilter } from "./filter";

/**
 * @description filters pages based on the page type
 * @param {TPageNavigationTabs} pageType
 * @param {TPage[]} pages
 * @returns {TPage[]}
 */
export const filterPagesByPageType = (pageType: TPageNavigationTabs, pages: TPage[]): TPage[] =>
  pages.filter((page) => {
    if (pageType === "public") return page.access === 0 && !page.archived_at;
    if (pageType === "private") return page.access === 1 && !page.archived_at;
    if (pageType === "archived") return page.archived_at;
    return true;
  });

/**
 * @description orders pages based on their status
 * @param {TPage[]} pages
 * @param {TPageFiltersSortKey | undefined} sortByKey
 * @param {TPageFiltersSortBy} sortByOrder
 * @returns {TPage[]}
 */
export const orderPages = (
  pages: TPage[],
  sortByKey: TPageFiltersSortKey | undefined,
  sortByOrder: TPageFiltersSortBy
): TPage[] => {
  let orderedPages: TPage[] = [];
  if (pages.length === 0 || !sortByKey) return [];

  // the shared order set by drag and drop; direction does not apply to it
  if (sortByKey === "manual") return sortPagesManually(pages);

  if (sortByKey === "name") {
    orderedPages = sortBy(pages, [(m) => m.name?.toLowerCase()]);
    if (sortByOrder === "desc") orderedPages = orderedPages.toReversed();
  }
  if (sortByKey === "created_at") {
    orderedPages = sortBy(pages, [(m) => m.created_at]);
    if (sortByOrder === "desc") orderedPages = orderedPages.toReversed();
  }
  if (sortByKey === "updated_at") {
    orderedPages = sortBy(pages, [(m) => m.updated_at]);
    if (sortByOrder === "desc") orderedPages = orderedPages.toReversed();
  }

  return orderedPages;
};

/**
 * @description filters pages based on the filters
 * @param {TPage} page
 * @param {TPageFilterProps | undefined} filters
 * @returns {boolean}
 */
export const shouldFilterPage = (page: TPage, filters: TPageFilterProps | undefined): boolean => {
  let fallsInFilters = true;
  Object.keys(filters ?? {}).forEach((key) => {
    const filterKey = key as keyof TPageFilterProps;
    if (filterKey === "created_by" && filters?.created_by && filters.created_by.length > 0)
      fallsInFilters = fallsInFilters && filters.created_by.includes(`${page.owned_by}`);
    if (filterKey === "created_at" && filters?.created_at && filters.created_at.length > 0) {
      const createdDate = getDate(page.created_at);
      filters?.created_at.forEach((dateFilter) => {
        fallsInFilters = fallsInFilters && !!createdDate && satisfiesDateFilter(createdDate, dateFilter);
      });
    }
  });
  if (filters?.favorites && !page.is_favorite) fallsInFilters = false;

  return fallsInFilters;
};

/**
 * @description returns the name of the project after checking for untitled page
 * @param {string | undefined} name
 * @returns {string}
 */
export const getPageName = (name: string | undefined) => {
  if (name === undefined) return "";
  if (!name || name.trim() === "") return "Untitled";
  return name;
};

export type TPageTree = {
  /** pages shown at the top level, in the order they were given */
  rootIds: string[];
  /** parent page id => its visible child page ids, in the order they were given */
  childIdsByParentId: Record<string, string[]>;
};

/**
 * @description groups pages into a tree, keeping the order of the input list at every level.
 * A page whose parent is not in the list (a private page of someone else, a page in another
 * tab, or an archived parent) is shown at the top level so it never disappears from the list.
 * A parent chain that loops back on itself is cut at the page where the loop is found.
 * @param {Pick<TPage, "id" | "parent">[]} pages
 * @returns {TPageTree}
 */
export const buildPageTree = (pages: Pick<TPage, "id" | "parent">[]): TPageTree => {
  const parentById = new Map<string, string | null>();
  pages.forEach((page) => {
    if (page.id) parentById.set(page.id, page.parent ?? null);
  });

  const isUnderVisibleParent = (pageId: string): boolean => {
    const parentId = parentById.get(pageId);
    if (!parentId || !parentById.has(parentId)) return false;
    // walk up and make sure we reach a root without coming back to this page
    const seen = new Set<string>([pageId]);
    let currentId: string | null | undefined = parentId;
    while (currentId && parentById.has(currentId)) {
      if (seen.has(currentId)) return false;
      seen.add(currentId);
      currentId = parentById.get(currentId);
    }
    return true;
  };

  const tree: TPageTree = { rootIds: [], childIdsByParentId: {} };
  parentById.forEach((parentId, pageId) => {
    if (parentId && isUnderVisibleParent(pageId)) {
      (tree.childIdsByParentId[parentId] ??= []).push(pageId);
    } else tree.rootIds.push(pageId);
  });
  return tree;
};

/**
 * @description returns the ids of every page below pageId in the given pages
 * @param {string} pageId
 * @param {Pick<TPage, "id" | "parent">[]} pages
 * @returns {Set<string>}
 */
export const getPageDescendantIds = (pageId: string, pages: Pick<TPage, "id" | "parent">[]): Set<string> => {
  const childIdsByParentId = new Map<string, string[]>();
  pages.forEach((page) => {
    if (!page.id || !page.parent) return;
    const siblings = childIdsByParentId.get(page.parent) ?? [];
    siblings.push(page.id);
    childIdsByParentId.set(page.parent, siblings);
  });

  const descendantIds = new Set<string>();
  const queue = [...(childIdsByParentId.get(pageId) ?? [])];
  while (queue.length > 0) {
    const currentId = queue.shift() as string;
    if (descendantIds.has(currentId) || currentId === pageId) continue;
    descendantIds.add(currentId);
    queue.push(...(childIdsByParentId.get(currentId) ?? []));
  }
  return descendantIds;
};

/**
 * @description the manual order: sort_order, then creation time, then id, the same tie-break
 * the server uses, so pages nobody has moved yet stay in creation order
 */
export const sortPagesManually = <T extends Pick<TPage, "id" | "sort_order" | "created_at">>(pages: T[]): T[] =>
  sortBy(pages, [
    (page) => page.sort_order ?? Number.MAX_SAFE_INTEGER,
    (page) => getDate(page.created_at)?.getTime() ?? 0,
    (page) => page.id,
  ]);

export type TPageTreeDropInstruction = "reorder-above" | "reorder-below" | "make-child";

/** where the reorder endpoint should put a page: under parent, right after after (null: first) */
export type TPageReorderPayload = { parent: string | null; after: string | null };

/**
 * @description turns a drop in the page tree into a reorder request, or null when the drop is
 * not allowed (onto itself or into its own subtree, or beside a page shown at the top level
 * only because its real parent is hidden, where "beside" has no meaning on the server).
 * Neighbours are taken from the pages as shown, skipping the dragged page and any page whose
 * real parent differs from the drop's parent.
 * @param tree the tree as shown
 * @param parentById every shown page's real parent
 */
export const getPageReorderPayload = (args: {
  tree: TPageTree;
  parentById: Record<string, string | null | undefined>;
  sourceId: string;
  targetId: string;
  instruction: TPageTreeDropInstruction;
}): TPageReorderPayload | null => {
  const { tree, parentById, sourceId, targetId, instruction } = args;
  if (sourceId === targetId) return null;
  // no drop into the dragged page's own subtree
  for (let id: string | null | undefined = parentById[targetId], depth = 0; id && depth < 1000; depth += 1) {
    if (id === sourceId) return null;
    id = parentById[id];
  }

  const realParentOf = (id: string) => parentById[id] ?? null;
  const lastRealChild = (parent: string | null, shown: string[]) => {
    for (let index = shown.length - 1; index >= 0; index -= 1) {
      if (shown[index] !== sourceId && realParentOf(shown[index]) === parent) return shown[index];
    }
    return null;
  };

  if (instruction === "make-child") {
    return { parent: targetId, after: lastRealChild(targetId, tree.childIdsByParentId[targetId] ?? []) };
  }

  const shownParent =
    Object.keys(tree.childIdsByParentId).find((id) => tree.childIdsByParentId[id].includes(targetId)) ?? null;
  const parent = realParentOf(targetId);
  if (parent !== shownParent) return null;

  if (instruction === "reorder-below") return { parent, after: targetId };

  const shownSiblings = shownParent ? tree.childIdsByParentId[shownParent] : tree.rootIds;
  const before = shownSiblings.slice(0, shownSiblings.indexOf(targetId));
  return { parent, after: lastRealChild(parent, before) };
};

/**
 * @description the reorder request that moves a page one place up or down among its siblings
 * as shown, or null when it is already first or last. Pages that only show at this level because
 * their real parent is hidden are not real siblings: they are skipped, and such a page cannot be
 * moved this way at all, the same as with drag and drop.
 * @param tree the tree as shown
 * @param parentById every shown page's real parent
 */
export const getPageSiblingMovePayload = (args: {
  tree: TPageTree;
  parentById: Record<string, string | null | undefined>;
  pageId: string;
  direction: "up" | "down";
}): TPageReorderPayload | null => {
  const { tree, parentById, pageId, direction } = args;
  const shownParent =
    Object.keys(tree.childIdsByParentId).find((id) => tree.childIdsByParentId[id].includes(pageId)) ?? null;
  const parent = parentById[pageId] ?? null;
  if (parent !== shownParent) return null;

  const shownSiblings = shownParent ? tree.childIdsByParentId[shownParent] : tree.rootIds;
  const realSiblings = shownSiblings.filter((id) => (parentById[id] ?? null) === parent);
  const index = realSiblings.indexOf(pageId);
  const neighbourId = realSiblings[direction === "up" ? index - 1 : index + 1];
  if (index === -1 || !neighbourId) return null;
  return getPageReorderPayload({
    tree,
    parentById,
    sourceId: pageId,
    targetId: neighbourId,
    instruction: direction === "up" ? "reorder-above" : "reorder-below",
  });
};

/**
 * @description one project's active page tree in the shared manual order: every page of the
 * project the user can see (the server only returns public pages and the user's own private
 * ones), all levels, archived pages left out as they live in the archive
 * @param {Pick<TPage, "id" | "parent" | "sort_order" | "created_at" | "archived_at" | "project_ids">[]} pages
 * @param {string} projectId
 * @returns {TPageTree}
 */
export const buildProjectPageTree = (
  pages: Pick<TPage, "id" | "parent" | "sort_order" | "created_at" | "archived_at" | "project_ids">[],
  projectId: string
): TPageTree =>
  buildPageTree(sortPagesManually(pages.filter((page) => !page.archived_at && page.project_ids?.includes(projectId))));
