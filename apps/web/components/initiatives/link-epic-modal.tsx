/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { Dialog, DialogContent } from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { EpicOutline, SearchOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { useTranslation } from "@plane/i18n";
import type { TInitiativeEpic } from "@plane/types";
// hooks
import { useInitiative } from "@/hooks/store/use-initiative";

type Props = {
  isOpen: boolean;
  workspaceSlug: string;
  initiativeId: string;
  onClose: () => void;
};

const SEARCH_DEBOUNCE_MS = 300;

/** Finds epics of the user's projects (where they are admin or member) that are not linked yet. */
export const InitiativeLinkEpicModal = observer(function InitiativeLinkEpicModal(props: Props) {
  const { isOpen, workspaceSlug, initiativeId, onClose } = props;
  const { t } = useTranslation();
  const { searchEpics, linkEpic } = useInitiative();

  const [search, setSearch] = useState("");
  const [results, setResults] = useState<TInitiativeEpic[] | null>(null);
  const [linkingId, setLinkingId] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    const runSearch = async () => {
      let epics: TInitiativeEpic[] = [];
      try {
        epics = await searchEpics(workspaceSlug, initiativeId, search.trim());
      } catch {
        // Shown as "no epics found"; linking itself reports its own errors.
      }
      if (!cancelled) setResults(epics);
    };
    const timer = setTimeout(() => void runSearch(), SEARCH_DEBOUNCE_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [isOpen, search, workspaceSlug, initiativeId, searchEpics]);

  useEffect(() => {
    if (isOpen) return;
    setSearch("");
    setResults(null);
  }, [isOpen]);

  const handleLink = async (epic: TInitiativeEpic) => {
    setLinkingId(epic.id);
    try {
      await linkEpic(workspaceSlug, initiativeId, epic.id);
      // Linked epics drop out of the candidates.
      setResults((current) => current?.filter((candidate) => candidate.id !== epic.id) ?? null);
    } catch {
      setToast({ type: "error", title: t("toast.error"), message: t("initiative.error_link") });
    } finally {
      setLinkingId(null);
    }
  };

  const title = t("initiative.link_epic");

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent size="md" aria-label={title}>
        <div className="flex min-h-0 flex-1 flex-col gap-4 p-4">
          <h2 className="text-h5-medium text-secondary">{title}</h2>
          <InputField
            size="lg"
            orientation="vertical"
            name="initiative-epic-search"
            aria-label={t("initiative.search_epics")}
            placeholder={t("initiative.search_epics")}
            startIcon={<SearchOutline />}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            autoComplete="off"
          />
          <ul className="flex max-h-80 flex-col overflow-y-auto">
            {results?.length === 0 && (
              <li className="py-6 text-center text-body-xs-regular text-tertiary">{t("initiative.no_epics_found")}</li>
            )}
            {results?.map((epic) => (
              <li key={epic.id} className="flex items-center gap-3 border-b border-subtle py-2 last:border-b-0">
                <EpicOutline className="size-4 flex-shrink-0 text-tertiary" />
                <span className="flex-shrink-0 text-caption-sm-regular text-tertiary">
                  {epic.project_identifier}-{epic.sequence_id}
                </span>
                <span className="min-w-0 flex-1 truncate text-body-xs-regular text-primary">{epic.name}</span>
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label={t("initiative.link_epic")}
                  loading={linkingId === epic.id}
                  disabled={linkingId !== null}
                  onClick={() => void handleLink(epic)}
                />
              </li>
            ))}
          </ul>
        </div>
      </DialogContent>
    </Dialog>
  );
});
