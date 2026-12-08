/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { cn } from "@plane/utils";
// local imports
import { getCommentSegments } from "./helpers";

type Props = {
  commentHtml: string;
  className?: string;
};

/** A comment's text with @mentions highlighted; rendered as text, never as HTML. */
export function PageCommentText(props: Props) {
  const { commentHtml, className } = props;

  return (
    <div className={cn("flex flex-col gap-1 text-body-xs-regular break-words", className)}>
      {getCommentSegments(commentHtml).map((paragraph) => (
        <p key={paragraph.key}>
          {paragraph.segments.map((segment) =>
            segment.mentionUserId ? (
              <span
                key={segment.key}
                data-mention-user-id={segment.mentionUserId}
                className="rounded-sm bg-accent-subtle px-0.5 text-accent-primary"
              >
                {segment.text}
              </span>
            ) : (
              <span key={segment.key}>{segment.text}</span>
            )
          )}
        </p>
      ))}
    </div>
  );
}
