/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import type { TMovePreview } from "@plane/types";
import { getMoveErrorTranslationKey, summarizeMovePreview } from "./move";

const preview = (overrides: Partial<TMovePreview> = {}): TMovePreview => ({
  kind: "issue",
  source: { workspace_slug: "ws", project_id: "p1", project_identifier: "SRC" },
  target: {
    workspace_slug: "ws",
    workspace_name: "WS",
    project_id: "p2",
    project_identifier: "DST",
    project_name: "Destination",
  },
  items: [
    {
      id: "1",
      name: "Root",
      old_key: "SRC-1",
      new_key: "DST-4",
      state: { from: "Doing", to: "Doing", matched_by: "name" },
    },
  ],
  labels: [],
  dropped: [],
  removed_people: [],
  fingerprint: "abc",
  ...overrides,
});

describe("summarizeMovePreview", () => {
  it("reports no changes when everything maps one to one", () => {
    const summary = summarizeMovePreview(preview({ labels: [{ item: "SRC-1", from: "Bug", to: "Bug" }] }));
    expect(summary.hasChanges).toBe(false);
    expect(summary.itemCount).toBe(1);
    expect(summary.labelsKept).toEqual([]);
  });

  it("splits labels into renamed and dropped, and lists state fallbacks", () => {
    const summary = summarizeMovePreview(
      preview({
        items: [
          { id: "1", name: "Root", state: { from: "Todo", to: "Backlog", matched_by: "default" } },
          { id: "2", name: "Child", state: { from: "Doing", to: "Doing", matched_by: "name" } },
        ],
        labels: [
          { item: "SRC-1", from: "Bug", to: "bug" },
          { item: "SRC-1", from: "Only here", to: null },
        ],
      })
    );
    expect(summary.stateChanges.map((item) => item.id)).toEqual(["1"]);
    expect(summary.labelsKept).toEqual([{ item: "SRC-1", from: "Bug", to: "bug" }]);
    expect(summary.labelsDropped).toEqual([{ item: "SRC-1", from: "Only here" }]);
    expect(summary.hasChanges).toBe(true);
  });

  it("groups dropped links by type in a fixed order", () => {
    const summary = summarizeMovePreview(
      preview({
        dropped: [
          { item: "SRC-2", type: "module", name: "Billing" },
          { item: "SRC-1", type: "cycle", name: "Sprint 3" },
          { item: "SRC-1", type: "parent", name: "SRC-9" },
        ],
      })
    );
    expect(summary.dropped.map((group) => group.type)).toEqual(["parent", "cycle", "module"]);
  });

  it("counts removed people and page warnings as changes", () => {
    expect(
      summarizeMovePreview(preview({ removed_people: [{ item: "SRC-1", type: "assignee", name: "Ana" }] })).hasChanges
    ).toBe(true);
    expect(
      summarizeMovePreview(
        preview({ kind: "page", warnings: [{ item: "Root", type: "hidden_children_stay", name: "" }] })
      ).hasChanges
    ).toBe(true);
  });
});

describe("getMoveErrorTranslationKey", () => {
  it("maps known codes and falls back for unknown ones", () => {
    expect(getMoveErrorTranslationKey("plan_changed")).toBe("move.errors.plan_changed");
    expect(getMoveErrorTranslationKey("something_new")).toBe("move.errors.generic");
    expect(getMoveErrorTranslationKey(undefined)).toBe("move.errors.generic");
  });
});
