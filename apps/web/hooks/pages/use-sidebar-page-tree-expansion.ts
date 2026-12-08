/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect, useState } from "react";

const storageKey = (workspaceSlug: string, projectId: string) =>
  `sidebar_page_tree_expanded:${workspaceSlug}:${projectId}`;

const read = (key: string): string[] => {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
};

/**
 * Which parts of one project's sidebar page tree a viewer has opened (the Pages item itself
 * and any pages), kept in this browser. Use one instance per project tree and pass it down,
 * so all its rows share one state. Storage can be unavailable (private windows, blocked site
 * data); the tree then simply forgets what was open.
 */
export const useSidebarPageTreeExpansion = (workspaceSlug: string, projectId: string) => {
  const key = storageKey(workspaceSlug, projectId);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set(read(key)));

  useEffect(() => setExpandedIds(new Set(read(key))), [key]);

  const write = useCallback(
    (next: Set<string>) => {
      setExpandedIds(next);
      try {
        window.localStorage.setItem(key, JSON.stringify([...next]));
      } catch {
        // not remembered across visits, still works for this one
      }
    },
    [key]
  );

  const isExpanded = useCallback((id: string) => expandedIds.has(id), [expandedIds]);

  const setExpanded = useCallback(
    (id: string, expanded: boolean) => {
      if (expandedIds.has(id) === expanded) return;
      const next = new Set(expandedIds);
      if (expanded) next.add(id);
      else next.delete(id);
      write(next);
    },
    [expandedIds, write]
  );

  const expandAll = useCallback(
    (ids: string[]) => {
      if (ids.every((id) => expandedIds.has(id))) return;
      write(new Set([...expandedIds, ...ids]));
    },
    [expandedIds, write]
  );

  return { isExpanded, setExpanded, expandAll };
};

export type TSidebarPageTreeExpansion = ReturnType<typeof useSidebarPageTreeExpansion>;

/** the id under which the project's Pages item itself is remembered as open */
export const PAGES_ITEM_EXPANSION_ID = "pages";
