/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
// plane imports
import { useTranslation } from "@plane/i18n";
import type { TPageCommentActivity } from "@plane/types";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
// hooks
import { usePageComments } from "@/hooks/store";
import { useMember } from "@/hooks/store/use-member";
// local imports
import { PageCommentText } from "./comment-text";

type Props = {
  pageId: string;
  threadId: string;
  /** changes when the thread changes, to reload what is shown */
  version: string;
};

/** Everything that happened in a thread, oldest first, with who and when. */
export const PageCommentThreadHistory = observer(function PageCommentThreadHistory(props: Props) {
  const { pageId, threadId, version } = props;
  const { t } = useTranslation();
  const { fetchActivity } = usePageComments();
  const { getUserDetails } = useMember();
  const [activity, setActivity] = useState<TPageCommentActivity[] | null>(null);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    let isCurrent = true;
    setHasError(false);
    fetchActivity(pageId, threadId)
      .then((result) => isCurrent && setActivity(result))
      .catch(() => isCurrent && setHasError(true));
    return () => {
      isCurrent = false;
    };
  }, [fetchActivity, pageId, threadId, version]);

  if (hasError)
    return (
      <p className="text-caption-sm-regular text-danger-primary">{t("page_navigation_pane.tabs.comments.error")}</p>
    );
  if (!activity) return <div aria-busy className="h-4 w-32 animate-pulse rounded-sm bg-layer-1" />;

  return (
    <ol
      aria-label={t("page_navigation_pane.tabs.comments.history.title")}
      className="flex flex-col gap-2 border-l border-subtle pl-3"
    >
      {activity.map((item) => {
        const who = item.actor
          ? (getUserDetails(item.actor)?.display_name ?? t("page_navigation_pane.tabs.comments.history.someone"))
          : t("page_navigation_pane.tabs.comments.history.someone");
        return (
          <li
            key={`${item.type}:${item.comment_id}:${item.at}`}
            className="flex flex-col gap-1 text-caption-sm-regular"
          >
            <span className="text-secondary">
              {/* whole sentences with the name as a variable: word order differs by language */}
              {t(`page_navigation_pane.tabs.comments.history.${item.type}`, { name: who })}
              <span className="text-tertiary">
                {" · "}
                {renderFormattedDate(item.at)} {renderFormattedTime(item.at, "12-hour")}
              </span>
            </span>
            {item.type === "edited" && item.previous_html && (
              <div className="rounded-sm bg-layer-1 px-2 py-1">
                <span className="text-tertiary">{t("page_navigation_pane.tabs.comments.history.previous")}</span>
                <PageCommentText commentHtml={item.previous_html} className="text-secondary" />
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
});
