/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TPageComment = {
  id: string;
  page: string;
  /** the thread's first comment for a reply, null for the first comment itself */
  parent: string | null;
  /** null once the thread's first comment was removed while it still had replies */
  actor: string | null;
  comment_html: string;
  comment_json: object;
  edited_at: string | null;
  edit_count: number;
  is_removed: boolean;
  resolved_at: string | null;
  resolved_by: string | null;
  /** id of the comment mark in the page document, for an inline comment */
  anchor_id: string | null;
  /** the text that was commented on, kept for when that text is later deleted */
  anchor_text: string;
  /** people @mentioned in this comment */
  mention_ids: string[];
  created_at: string;
  updated_at: string;
};

/** one step in a thread's history, oldest first */
export type TPageCommentActivity = {
  type: "created" | "replied" | "edited" | "removed" | "resolved" | "reopened";
  comment_id: string;
  /** null when not shown, e.g. the author of a removed thread starter */
  actor: string | null;
  at: string;
  /** for "edited": the text the edit replaced */
  previous_html?: string;
};

/** someone the @mention picker offers; only those with access can be tagged */
export type TPageCommentMentionable = {
  id: string;
  display_name: string;
  first_name: string;
  last_name: string;
  avatar_url: string | null;
  can_access: boolean;
};

export type TPageCommentEdit = {
  id: string;
  comment: string;
  comment_html: string;
  comment_json: object;
  created_by: string;
  created_at: string;
};

export type TPageCommentCreatePayload = {
  comment_html: string;
  comment_json?: object;
  parent?: string | null;
  anchor_id?: string | null;
  anchor_text?: string;
};

export type TPageCommentUpdatePayload = {
  comment_html: string;
  comment_json?: object;
};
