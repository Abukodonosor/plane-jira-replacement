/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useId, useMemo, useRef, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import { Button } from "@makeplane/propel/components/button";
import { TextArea } from "@makeplane/propel/components/text-area";
import type { TPageCommentMentionable } from "@plane/types";
import type { TPageCommentMentionToken } from "@plane/utils";
import { cn, getMentionQuery, plainTextToCommentHtml } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";

const MAX_SUGGESTIONS = 8;

type Props = {
  pageId: string;
  placeholder: string;
  submitLabel: string;
  initialText?: string;
  initialMentions?: TPageCommentMentionToken[];
  onSubmit: (commentHtml: string) => Promise<void>;
  onCancel?: () => void;
};

const matches = (person: TPageCommentMentionable, query: string) => {
  const needle = query.toLowerCase();
  return [person.display_name, person.first_name, person.last_name].some((value) =>
    (value ?? "").toLowerCase().includes(needle)
  );
};

/**
 * Plain-text comment input with @mentions. Typing "@" lists the workspace's members: those who
 * can see the page can be picked (arrow keys and Enter, or a click); the others are shown
 * disabled with a "no access" hint. The server checks every mention again on save.
 */
export const PageCommentComposer = observer(function PageCommentComposer(props: Props) {
  const { pageId, placeholder, submitLabel, initialText = "", initialMentions = [], onSubmit, onCancel } = props;
  const { t } = useTranslation();
  const { mentionableByPageId, fetchMentionable } = usePageComments();
  const listId = useId();
  // propel's TextArea is typed with input-element events (Base UI field control); the element is
  // a textarea, and only the selection API both share is used
  const textAreaRef = useRef<HTMLTextAreaElement & HTMLInputElement>(null);
  // states
  const [text, setText] = useState(initialText);
  const [mentions, setMentions] = useState<TPageCommentMentionToken[]>(initialMentions);
  const [mentionQuery, setMentionQuery] = useState<{ start: number; query: string } | null>(null);
  const [highlighted, setHighlighted] = useState(0);
  const [isSubmitting, setIsSubmitting] = useState(false);
  // derived values
  // a picked person whose label was edited away is no longer mentioned
  const liveMentions = mentions.filter((mention) => text.includes(mention.label));
  const commentHtml = plainTextToCommentHtml(text, liveMentions);
  const people = mentionableByPageId[pageId];
  const suggestions = useMemo(() => {
    if (!mentionQuery || !people) return [];
    const found = people.filter((person) => matches(person, mentionQuery.query));
    // people who can be tagged first
    return [...found.filter((p) => p.can_access), ...found.filter((p) => !p.can_access)].slice(0, MAX_SUGGESTIONS);
  }, [mentionQuery, people]);
  const selectable = suggestions.filter((person) => person.can_access);
  const isPickerOpen = !!mentionQuery;
  const activePerson = selectable[Math.min(highlighted, selectable.length - 1)];

  const updateMentionQuery = (value: string, caret: number) => {
    const query = getMentionQuery(value, caret);
    setMentionQuery(query);
    setHighlighted(0);
    if (query) fetchMentionable(pageId).catch(() => setMentionQuery(null));
  };

  const pick = (person: TPageCommentMentionable) => {
    if (!mentionQuery || !person.can_access) return;
    const caret = textAreaRef.current?.selectionStart ?? text.length;
    const label = `@${person.display_name}`;
    const next = `${text.slice(0, mentionQuery.start)}${label} ${text.slice(caret)}`;
    setText(next);
    setMentions((previous) => [...previous.filter((m) => m.label !== label), { userId: person.id, label }]);
    setMentionQuery(null);
    const nextCaret = mentionQuery.start + label.length + 1;
    requestAnimationFrame(() => textAreaRef.current?.setSelectionRange(nextCaret, nextCaret));
  };

  const handleSubmit = async () => {
    if (!commentHtml || isSubmitting) return;
    setIsSubmitting(true);
    try {
      await onSubmit(commentHtml);
      setText("");
      setMentions([]);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleKeyDown = (e: {
    key: string;
    metaKey: boolean;
    ctrlKey: boolean;
    preventDefault: () => void;
    stopPropagation: () => void;
  }) => {
    if (isPickerOpen) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (selectable.length === 0) return;
        const step = e.key === "ArrowDown" ? 1 : -1;
        setHighlighted((current) => (current + step + selectable.length) % selectable.length);
        return;
      }
      if ((e.key === "Enter" || e.key === "Tab") && !e.metaKey && !e.ctrlKey && activePerson) {
        e.preventDefault();
        pick(activePerson);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        setMentionQuery(null);
        return;
      }
    }
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      void handleSubmit();
    }
    if (e.key === "Escape" && onCancel) onCancel();
  };

  return (
    <div className="relative flex flex-col gap-2">
      <TextArea
        ref={textAreaRef}
        size="md"
        surface="field"
        autoResize
        maxRows={8}
        aria-label={placeholder}
        placeholder={placeholder}
        value={text}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={isPickerOpen}
        aria-controls={isPickerOpen ? listId : undefined}
        aria-activedescendant={isPickerOpen && activePerson ? `${listId}-${activePerson.id}` : undefined}
        onChange={(e) => {
          setText(e.target.value);
          updateMentionQuery(e.target.value, e.target.selectionStart ?? e.target.value.length);
        }}
        onClick={(e) => updateMentionQuery(e.currentTarget.value, e.currentTarget.selectionStart ?? 0)}
        onBlur={() => setTimeout(() => setMentionQuery(null), 150)}
        onKeyDown={handleKeyDown}
      />
      {isPickerOpen && (
        <ul
          id={listId}
          role="listbox"
          aria-label={t("page_navigation_pane.tabs.comments.mention.label")}
          className="absolute top-full z-10 mt-1 max-h-60 w-full overflow-y-auto rounded-md border border-subtle bg-surface-1 py-1 shadow-raised-200"
        >
          {!people && <li className="px-3 py-2 text-caption-sm-regular text-tertiary">…</li>}
          {people && suggestions.length === 0 && (
            <li className="px-3 py-2 text-caption-sm-regular text-tertiary">
              {t("page_navigation_pane.tabs.comments.mention.empty")}
            </li>
          )}
          {suggestions.map((person) => {
            const isActive = person.can_access && person.id === activePerson?.id;
            return (
              <li
                key={person.id}
                id={`${listId}-${person.id}`}
                role="option"
                aria-selected={isActive}
                aria-disabled={!person.can_access}
                className={cn(
                  "flex cursor-pointer items-center justify-between gap-2 px-3 py-1.5 text-body-xs-regular",
                  {
                    "bg-layer-2": isActive,
                    "cursor-not-allowed text-tertiary": !person.can_access,
                  }
                )}
                // keep focus in the text box so the caret position is still known; keyboard
                // selection happens there (combobox pattern), options are never focused
                onMouseDown={(e) => e.preventDefault()}
                // oxlint-disable-next-line jsx-a11y/click-events-have-key-events
                onClick={() => pick(person)}
              >
                <span className="truncate">{person.display_name}</span>
                {!person.can_access && (
                  <span className="shrink-0 text-caption-sm-regular">
                    {t("page_navigation_pane.tabs.comments.mention.no_access")}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label={t("page_navigation_pane.tabs.comments.cancel")}
            onClick={onCancel}
          />
        )}
        <Button
          variant="primary"
          size="sm"
          stretch="auto"
          label={submitLabel}
          disabled={!commentHtml || isSubmitting}
          onClick={() => void handleSubmit()}
        />
      </div>
    </div>
  );
});
