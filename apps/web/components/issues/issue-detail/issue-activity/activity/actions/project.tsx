/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
import { MoveHorizontalOutline } from "@makeplane/propel/icons";
import { useTranslation } from "@plane/i18n";
// hooks
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
// components
import { IssueActivityBlockComponent } from "./";

type TIssueProjectActivity = { activityId: string; ends: "top" | "bottom" | undefined };

/** The work item moved to another project: old key → new key. */
export const IssueProjectActivity = observer(function IssueProjectActivity(props: TIssueProjectActivity) {
  const { activityId, ends } = props;
  const { t } = useTranslation();
  const {
    activity: { getActivityById },
  } = useIssueDetail();

  const activity = getActivityById(activityId);

  if (!activity) return <></>;
  return (
    <IssueActivityBlockComponent
      icon={<MoveHorizontalOutline width={14} height={14} className="text-secondary" aria-hidden="true" />}
      activityId={activityId}
      ends={ends}
    >
      <>{t("move.activity", { from: activity.old_value ?? "", to: activity.new_value ?? "" })}</>
    </IssueActivityBlockComponent>
  );
});
