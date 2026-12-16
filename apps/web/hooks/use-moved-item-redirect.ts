/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect } from "react";
import useSWR from "swr";
import type { TMovedItemLocation, TMoveKind } from "@plane/types";
import { useAppRouter } from "@/hooks/use-app-router";
import { MoveService } from "@/services/move.service";

const moveService = new MoveService();

export type TMovedItemQuery = { kind: TMoveKind; identifier?: string; project_id?: string; id?: string };

/**
 * When an item can't be loaded at an old link, asks whether it was moved and, if the
 * user can see it at its new place, replaces the URL with that place. Pass `null` until
 * the item is known to be missing. The server answers 404 both for "never moved" and
 * for "moved somewhere you can't see", so a missing item stays missing either way.
 */
export const useMovedItemRedirect = (
  workspaceSlug: string,
  query: TMovedItemQuery | null,
  buildUrl: (location: TMovedItemLocation) => string
) => {
  const router = useAppRouter();
  const { data, error } = useSWR(
    query ? ["MOVED_ITEM", workspaceSlug, query.kind, query.identifier, query.project_id, query.id] : null,
    () => moveService.resolve(workspaceSlug, query as TMovedItemQuery),
    { shouldRetryOnError: false, revalidateOnFocus: false, revalidateIfStale: false }
  );

  useEffect(() => {
    if (data) router.replace(buildUrl(data));
    // oxlint-disable-next-line eslint-plugin-react-hooks/exhaustive-deps
  }, [data]);

  return { isChecking: !!query && !data && !error, isMoved: !!data };
};
