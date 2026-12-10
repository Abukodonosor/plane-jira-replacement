/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useEffect } from "react";

/*
 * A page's title lives in its collaborative document, and the live server copies it to the
 * page name. Renaming through the API would leave the old title in the document, which would
 * then win, so "Rename" in the sidebar asks the open editor to select the title instead.
 */
const pendingPageIds = new Set<string>();
const listeners = new Set<(pageId: string) => void>();

/** asks the editor of pageId to select its title once it is open and synced */
export const requestPageTitleFocus = (pageId: string) => {
  pendingPageIds.add(pageId);
  listeners.forEach((listener) => listener(pageId));
};

/**
 * Used by the page editor: tryFocus selects the title and returns true, or returns false while
 * it cannot yet (still syncing, not editable). Call the returned function again when that changes.
 */
export const usePageTitleFocusRequest = (pageId: string | undefined, tryFocus: () => boolean) => {
  const consume = useCallback(() => {
    if (!pageId || !pendingPageIds.has(pageId)) return;
    if (tryFocus()) pendingPageIds.delete(pageId);
  }, [pageId, tryFocus]);

  useEffect(() => {
    const listener = (requestedId: string) => {
      if (requestedId === pageId) consume();
    };
    listeners.add(listener);
    consume();
    return () => {
      listeners.delete(listener);
    };
  }, [pageId, consume]);

  return consume;
};
