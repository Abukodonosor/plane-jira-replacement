/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/**
 * Where files pasted or dropped into a work item comment go.
 *
 * The comment editor can only embed images. Anything else used to vanish: the editor's
 * paste/drop handler swallowed the event and inserted nothing. So:
 *  - every file is an image the editor embeds → `"editor"`, unchanged behaviour;
 *  - at least one file is not → `"attachments"`: the whole batch is uploaded as work item
 *    attachments (same permission, type and size checks as the Attachments section) and linked
 *    from the comment. One paste/drop event cannot be split between our handler and the editor,
 *    so a mixed batch is handled as attachments as a whole;
 *  - no files (plain text paste) → `"none"`, leave the event alone.
 */
export const routeCommentFiles = (
  files: readonly Pick<File, "type">[],
  editorImageMimeTypes: readonly string[]
): "editor" | "attachments" | "none" => {
  if (files.length === 0) return "none";
  return files.every((file) => editorImageMimeTypes.includes(file.type)) ? "editor" : "attachments";
};

const HTML_ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};
const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => HTML_ESCAPES[char]);

export type TCommentAttachmentLink = { name: string; url: string };

/**
 * Comment HTML linking uploaded attachments, one paragraph each: `📎 report.pdf`.
 *
 * `url` must be the attachment's app URL (`asset_url`, behind Plane's permission checks, which
 * redirects to a short-lived download link when clicked), never a presigned storage URL: the
 * comment is stored and shown long after such a link expires. Names are escaped and anything
 * that is not an http(s) URL is dropped, so a crafted file name cannot inject markup.
 */
export const buildCommentAttachmentLinksHtml = (links: readonly TCommentAttachmentLink[]): string =>
  links
    .filter((link) => /^https?:\/\//i.test(link.url))
    .map(
      (link) =>
        `<p><a href="${escapeHtml(link.url)}" target="_blank" rel="noopener noreferrer">📎 ${escapeHtml(
          link.name.trim() || "attachment"
        )}</a></p>`
    )
    .join("");
