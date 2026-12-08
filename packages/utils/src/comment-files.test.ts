/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { buildCommentAttachmentLinksHtml, routeCommentFiles } from "./comment-files";

const IMAGES = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const file = (type: string) => ({ type });

describe("routeCommentFiles", () => {
  it("leaves a paste without files alone", () => {
    expect(routeCommentFiles([], IMAGES)).toBe("none");
  });

  it("lets the editor embed images, as before", () => {
    expect(routeCommentFiles([file("image/png"), file("image/jpeg")], IMAGES)).toBe("editor");
  });

  it("turns other files into attachments instead of dropping them", () => {
    expect(routeCommentFiles([file("application/pdf")], IMAGES)).toBe("attachments");
    expect(routeCommentFiles([file("")], IMAGES)).toBe("attachments");
  });

  it("handles a mixed batch as attachments, since one event cannot be split", () => {
    expect(routeCommentFiles([file("image/png"), file("text/csv")], IMAGES)).toBe("attachments");
  });

  it("treats an image type the editor cannot embed as an attachment", () => {
    expect(routeCommentFiles([file("image/svg+xml")], IMAGES)).toBe("attachments");
  });
});

describe("buildCommentAttachmentLinksHtml", () => {
  it("links each attachment in its own paragraph", () => {
    expect(
      buildCommentAttachmentLinksHtml([
        { name: "report.pdf", url: "https://plane.example.com/api/assets/v2/a/" },
        { name: "data.csv", url: "https://plane.example.com/api/assets/v2/b/" },
      ])
    ).toBe(
      '<p><a href="https://plane.example.com/api/assets/v2/a/" target="_blank" rel="noopener noreferrer">📎 report.pdf</a></p>' +
        '<p><a href="https://plane.example.com/api/assets/v2/b/" target="_blank" rel="noopener noreferrer">📎 data.csv</a></p>'
    );
  });

  it("escapes file names so they cannot inject markup", () => {
    const html = buildCommentAttachmentLinksHtml([
      { name: '<img src=x onerror="alert(1)">.pdf', url: "https://plane.example.com/a/" },
    ]);
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;.pdf");
  });

  it("drops non-http links", () => {
    expect(buildCommentAttachmentLinksHtml([{ name: "x", url: "javascript:alert(1)" }])).toBe("");
    expect(buildCommentAttachmentLinksHtml([{ name: "x", url: "/relative/path" }])).toBe("");
  });

  it("names a file without a name", () => {
    expect(buildCommentAttachmentLinksHtml([{ name: "  ", url: "https://p.example.com/a/" }])).toContain(
      "📎 attachment</a>"
    );
  });
});
