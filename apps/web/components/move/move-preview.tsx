/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { useTranslation } from "@plane/i18n";
import type { TMovePreview } from "@plane/types";
import { summarizeMovePreview } from "@plane/utils";

function Section(props: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1">
      <h3 className="text-body-xs-medium text-secondary">{props.title}</h3>
      <ul className="flex flex-col gap-0.5 text-body-xs-regular text-primary">{props.children}</ul>
    </section>
  );
}

/** What a move will do, as the server planned it. The dialog only moves this exact plan. */
export function MovePreview(props: { preview: TMovePreview }) {
  const { preview } = props;
  const { t } = useTranslation();
  const summary = summarizeMovePreview(preview);
  const root = preview.items[0];

  return (
    <div className="flex flex-col gap-3" aria-live="polite">
      <div className="flex flex-col gap-1">
        <p className="text-body-sm-medium">
          {preview.target.workspace_slug === preview.source.workspace_slug
            ? t("move.preview.heading", {
                project: `${preview.target.project_name} (${preview.target.project_identifier})`,
              })
            : t("move.preview.heading_other_workspace", {
                project: `${preview.target.project_name} (${preview.target.project_identifier})`,
                workspace: preview.target.workspace_name,
              })}
        </p>
        <p className="text-body-xs-regular text-secondary">
          {t(`move.preview.items.${preview.kind}`, { count: summary.itemCount })}
        </p>
        {preview.kind === "issue" && root?.old_key && root.new_key && (
          <p className="text-body-xs-regular text-secondary">
            {t("move.preview.new_key", { old: root.old_key, new: root.new_key })}
          </p>
        )}
        <p className="text-body-xs-regular text-tertiary">{t(`move.preview.kept_${preview.kind}`)}</p>
      </div>

      {summary.stateChanges.length > 0 && (
        <Section title={t("move.preview.state_changes")}>
          {summary.stateChanges.map((item) => (
            <li key={item.id}>
              {t("move.preview.change", {
                item: item.old_key ?? item.name,
                from: item.state?.from ?? "—",
                to: item.state?.to,
              })}
            </li>
          ))}
        </Section>
      )}
      {summary.labelsKept.length > 0 && (
        <Section title={t("move.preview.labels_renamed")}>
          {summary.labelsKept.map((label) => (
            <li key={`${label.item}-${label.from}`}>{t("move.preview.change", label)}</li>
          ))}
        </Section>
      )}
      {summary.labelsDropped.length > 0 && (
        <Section title={t("move.preview.labels_dropped")}>
          {summary.labelsDropped.map((label) => (
            <li key={`${label.item}-${label.from}`}>
              {t("move.preview.entry", { item: label.item, name: label.from })}
            </li>
          ))}
        </Section>
      )}
      {summary.dropped.length > 0 && (
        <Section title={t("move.preview.dropped")}>
          {summary.dropped.flatMap((group) =>
            group.entries.map((entry) => (
              <li key={`${group.type}-${entry.item}-${entry.name}`}>
                {t("move.preview.entry", {
                  item: entry.item,
                  name: [t(`move.preview.dropped_types.${group.type}`), entry.name].filter(Boolean).join(" "),
                })}
              </li>
            ))
          )}
        </Section>
      )}
      {summary.removedPeople.length > 0 && (
        <Section title={t("move.preview.removed_people")}>
          {summary.removedPeople.map((person) => (
            <li key={`${person.item}-${person.type}-${person.name}`}>
              {t("move.preview.entry", {
                item: person.item,
                name: `${t(`move.preview.people_types.${person.type}`)} ${person.name}`,
              })}
            </li>
          ))}
        </Section>
      )}
      {summary.warnings.length > 0 && (
        <ul className="flex flex-col gap-0.5 text-body-xs-regular text-warning-primary" role="note">
          {summary.warnings.map((warning) => (
            <li key={`${warning.type}-${warning.item}-${warning.name}`}>
              {t(`move.preview.warnings.${warning.type}`, warning)}
            </li>
          ))}
        </ul>
      )}
      {!summary.hasChanges && <p className="text-body-xs-regular text-tertiary">{t("move.preview.no_changes")}</p>}
    </div>
  );
}
