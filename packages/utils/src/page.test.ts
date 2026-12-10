/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import {
  buildPageTree,
  getPageDescendantIds,
  sortPagesManually,
  getPageReorderPayload,
  getPageSiblingMovePayload,
  buildProjectPageTree,
} from "./page";
import type { TPageTreeDropInstruction } from "./page";

const page = (id: string, parent: string | null = null) => ({ id, parent });

describe("buildPageTree", () => {
  it("nests pages under their parent and keeps the input order at every level", () => {
    const tree = buildPageTree([page("b"), page("a"), page("a2", "a"), page("a1", "a"), page("a1x", "a1")]);

    expect(tree.rootIds).toEqual(["b", "a"]);
    expect(tree.childIdsByParentId).toEqual({ a: ["a2", "a1"], a1: ["a1x"] });
  });

  it("shows a page whose parent is not visible at the top level", () => {
    // "hidden" is someone else's private page, so it is not in the list
    const tree = buildPageTree([page("a"), page("orphan", "hidden"), page("orphanChild", "orphan")]);

    expect(tree.rootIds).toEqual(["a", "orphan"]);
    expect(tree.childIdsByParentId).toEqual({ orphan: ["orphanChild"] });
  });

  it("never drops pages that form a cycle", () => {
    const tree = buildPageTree([page("x", "y"), page("y", "x"), page("z", "z")]);

    expect(tree.rootIds.toSorted()).toEqual(["x", "y", "z"]);
    expect(tree.childIdsByParentId).toEqual({});
  });

  it("treats a missing parent as a top level page", () => {
    expect(buildPageTree([{ id: "a", parent: undefined }]).rootIds).toEqual(["a"]);
  });
});

describe("getPageDescendantIds", () => {
  const pages = [page("root"), page("child", "root"), page("grandchild", "child"), page("other")];

  it("returns every page below the given page", () => {
    expect([...getPageDescendantIds("root", pages)].toSorted()).toEqual(["child", "grandchild"]);
  });

  it("returns nothing for a leaf page", () => {
    expect(getPageDescendantIds("grandchild", pages).size).toBe(0);
  });

  it("stops on cycles", () => {
    expect([...getPageDescendantIds("x", [page("x", "y"), page("y", "x")])]).toEqual(["y"]);
  });
});

describe("sortPagesManually", () => {
  it("orders by sort_order, then creation time, then id", () => {
    const pages = [
      { id: "late-tie", sort_order: 65535, created_at: new Date("2026-01-03") },
      { id: "moved-first", sort_order: 10, created_at: new Date("2026-01-04") },
      { id: "early-tie", sort_order: 65535, created_at: new Date("2026-01-01") },
    ];

    expect(sortPagesManually(pages).map((p) => p.id)).toEqual(["moved-first", "early-tie", "late-tie"]);
  });
});

describe("getPageReorderPayload", () => {
  // a, b (with child b1, b2), c at the top level; "orphan" shown at the top level although its
  // real parent "hidden" is not shown
  const tree = { rootIds: ["a", "b", "orphan", "c"], childIdsByParentId: { b: ["b1", "b2"] } };
  const parentById = { a: null, b: null, b1: "b", b2: "b", c: null, orphan: "hidden" };
  const payload = (sourceId: string, targetId: string, instruction: TPageTreeDropInstruction) =>
    getPageReorderPayload({ tree, parentById, sourceId, targetId, instruction });

  it("drops below a page right after it", () => {
    expect(payload("a", "c", "reorder-below")).toEqual({ parent: null, after: "c" });
  });

  it("drops above a page after its previous real sibling", () => {
    expect(payload("a", "b", "reorder-above")).toEqual({ parent: null, after: null });
    // the orphan before c is skipped: it is not really a top level page
    expect(payload("a", "c", "reorder-above")).toEqual({ parent: null, after: "b" });
  });

  it("skips the dragged page when finding the neighbour", () => {
    expect(payload("b", "c", "reorder-above")).toEqual({ parent: null, after: "a" });
  });

  it("nests at the end of the target's children", () => {
    expect(payload("a", "b", "make-child")).toEqual({ parent: "b", after: "b2" });
    expect(payload("a", "c", "make-child")).toEqual({ parent: "c", after: null });
  });

  it("moves a child out to a sibling position", () => {
    expect(payload("b1", "a", "reorder-below")).toEqual({ parent: null, after: "a" });
  });

  it("refuses drops onto itself or into its own subtree", () => {
    expect(payload("b", "b", "make-child")).toBeNull();
    expect(payload("b", "b1", "make-child")).toBeNull();
    expect(payload("b", "b2", "reorder-above")).toBeNull();
  });

  it("refuses to place pages beside one whose real parent is hidden", () => {
    expect(payload("a", "orphan", "reorder-below")).toBeNull();
    expect(payload("a", "orphan", "make-child")).toEqual({ parent: "orphan", after: null });
  });
});

const projectTreePage = (id: string, fields: Record<string, unknown> = {}) => ({
  id,
  parent: null as string | null,
  sort_order: 1000,
  created_at: new Date("2026-01-01"),
  archived_at: null as string | null,
  project_ids: ["p1"],
  ...fields,
});

describe("buildProjectPageTree", () => {
  it("orders every level manually and keeps only the project's active pages", () => {
    const tree = buildProjectPageTree(
      [
        projectTreePage("second", { sort_order: 2000 }),
        projectTreePage("first", { sort_order: 1000 }),
        projectTreePage("child-b", { parent: "first", sort_order: 20 }),
        projectTreePage("child-a", { parent: "first", sort_order: 10 }),
        projectTreePage("archived", { archived_at: "2026-02-01" }),
        projectTreePage("other-project", { project_ids: ["p2"] }),
      ],
      "p1"
    );

    expect(tree.rootIds).toEqual(["first", "second"]);
    expect(tree.childIdsByParentId).toEqual({ first: ["child-a", "child-b"] });
  });

  it("shows a page whose parent is archived at the top level instead of dropping it", () => {
    const tree = buildProjectPageTree(
      [projectTreePage("parent", { archived_at: "2026-02-01" }), projectTreePage("child", { parent: "parent" })],
      "p1"
    );

    expect(tree.rootIds).toEqual(["child"]);
  });
});

describe("getPageSiblingMovePayload", () => {
  // a, b (with child b1, b2, b3), orphan (real parent hidden), c at the top level
  const tree = { rootIds: ["a", "b", "orphan", "c"], childIdsByParentId: { b: ["b1", "b2", "b3"] } };
  const parentById = { a: null, b: null, b1: "b", b2: "b", b3: "b", c: null, orphan: "hidden" };
  const move = (pageId: string, direction: "up" | "down") =>
    getPageSiblingMovePayload({ tree, parentById, pageId, direction });

  it("moves a top level page one place up or down", () => {
    expect(move("c", "up")).toEqual({ parent: null, after: "a" });
    expect(move("a", "down")).toEqual({ parent: null, after: "b" });
  });

  it("moves a subpage within its parent", () => {
    expect(move("b2", "up")).toEqual({ parent: "b", after: null });
    expect(move("b2", "down")).toEqual({ parent: "b", after: "b3" });
    expect(move("b3", "up")).toEqual({ parent: "b", after: "b1" });
  });

  it("skips pages shown at the level only because their parent is hidden", () => {
    // the orphan between b and c is not c's real sibling
    expect(move("b", "down")).toEqual({ parent: null, after: "c" });
  });

  it("returns null at the edges", () => {
    expect(move("a", "up")).toBeNull();
    expect(move("c", "down")).toBeNull();
    expect(move("b1", "up")).toBeNull();
    expect(move("b3", "down")).toBeNull();
  });

  it("does not move a page shown at the top level only because its parent is hidden", () => {
    expect(move("orphan", "up")).toBeNull();
    expect(move("orphan", "down")).toBeNull();
  });

  it("returns null for a page that is not shown", () => {
    expect(move("missing", "up")).toBeNull();
  });
});
