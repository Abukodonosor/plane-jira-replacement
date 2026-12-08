/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TPageComment } from "@plane/types";
import {
  filterPageCommentThreads,
  getMentionQuery,
  groupPageCommentThreads,
  plainTextToCommentHtml,
} from "./page-comment";

const comment = (id: string, created_at: string, fields: Partial<TPageComment> = {}): TPageComment => ({
  id,
  page: "p",
  parent: null,
  actor: "u",
  comment_html: `<p>${id}</p>`,
  comment_json: {},
  edited_at: null,
  edit_count: 0,
  is_removed: false,
  resolved_at: null,
  resolved_by: null,
  anchor_id: null,
  anchor_text: "",
  mention_ids: [],
  created_at,
  updated_at: created_at,
  ...fields,
});

describe("groupPageCommentThreads", () => {
  it("groups replies under their thread, oldest first at both levels", () => {
    const threads = groupPageCommentThreads([
      comment("r2", "2026-01-04", { parent: "b" }),
      comment("b", "2026-01-02"),
      comment("a", "2026-01-01"),
      comment("r1", "2026-01-03", { parent: "b" }),
    ]);

    expect(threads.map((t) => t.root.id)).toEqual(["a", "b"]);
    expect(threads[1].replies.map((r) => r.id)).toEqual(["r1", "r2"]);
  });

  it("drops replies whose thread is gone", () => {
    expect(groupPageCommentThreads([comment("r", "2026-01-01", { parent: "missing" })])).toEqual([]);
  });

  it("reports inline threads whose text left the document as detached", () => {
    const comments = [
      comment("kept", "2026-01-01", { anchor_id: "m1" }),
      comment("gone", "2026-01-02", { anchor_id: "m2" }),
      comment("page-level", "2026-01-03"),
    ];

    const threads = groupPageCommentThreads(comments, new Set(["m1"]));

    expect(threads.map((t) => [t.root.id, t.isDetached])).toEqual([
      ["kept", false],
      ["gone", true],
      ["page-level", false],
    ]);
  });

  it("does not call anything detached before the document is known", () => {
    const [thread] = groupPageCommentThreads([comment("a", "2026-01-01", { anchor_id: "m1" })]);

    expect(thread.isDetached).toBe(false);
  });
});

describe("filterPageCommentThreads", () => {
  const threads = groupPageCommentThreads([
    comment("open", "2026-01-01"),
    comment("done", "2026-01-02", { resolved_at: "2026-01-03" }),
  ]);

  it.each([
    ["open", ["open"]],
    ["resolved", ["done"]],
    ["all", ["open", "done"]],
  ] as const)("keeps %s threads", (filter, ids) => {
    expect(filterPageCommentThreads(threads, filter).map((t) => t.root.id)).toEqual(ids);
  });
});

describe("plainTextToCommentHtml", () => {
  it("escapes markup and makes one paragraph per non-empty line", () => {
    expect(plainTextToCommentHtml('a <b>&"x"\n\n  second  ')).toBe("<p>a &lt;b&gt;&amp;&quot;x&quot;</p><p>second</p>");
  });

  it("returns nothing for blank input", () => {
    expect(plainTextToCommentHtml(" \n \n")).toBe("");
  });
});

describe("plainTextToCommentHtml with mentions", () => {
  it("wraps picked people as mentions and escapes the rest", () => {
    const html = plainTextToCommentHtml("ask @dana smith & @dana <now>", [
      { userId: "u1", label: "@dana" },
      { userId: "u2", label: "@dana smith" },
    ]);

    expect(html).toBe(
      '<p>ask <span data-mention-user-id="u2">@dana smith</span> &amp; <span data-mention-user-id="u1">@dana</span> &lt;now&gt;</p>'
    );
  });

  it("leaves typed lookalikes as text", () => {
    expect(plainTextToCommentHtml("hi @omar", [{ userId: "u1", label: "@dana" }])).toBe("<p>hi @omar</p>");
  });

  it("does not let a label inject markup", () => {
    expect(plainTextToCommentHtml('@x"><b>', [{ userId: 'u"1', label: '@x"><b>' }])).toBe(
      '<p><span data-mention-user-id="u&quot;1">@x&quot;&gt;&lt;b&gt;</span></p>'
    );
  });
});

describe("getMentionQuery", () => {
  it.each([
    ["hello @da", 9, { start: 6, query: "da" }],
    ["@", 1, { start: 0, query: "" }],
    ["line\n@om", 8, { start: 5, query: "om" }],
  ])("finds the query in %j", (text, caret, expected) => {
    expect(getMentionQuery(text, caret)).toEqual(expected);
  });

  it.each([
    ["email@example.com", 17],
    ["@dana done", 10],
    ["no mention", 10],
  ])("ignores %j", (text, caret) => {
    expect(getMentionQuery(text, caret)).toBeNull();
  });
});
