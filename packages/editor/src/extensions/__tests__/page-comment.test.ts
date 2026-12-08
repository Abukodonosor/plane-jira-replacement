/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { Editor } from "@tiptap/core";
import { generateHTML, generateJSON } from "@tiptap/html/server";
import { StarterKit } from "@tiptap/starter-kit";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createDocumentCodecs } from "@/helpers/document-codecs";
import { getPageCommentRefHelpers } from "@/helpers/page-comment-ref";
import { PageCommentExtension, findPageCommentRanges, getPageCommentIds } from "../page-comment";

const { getBinaryDataFromDocumentEditorHTMLString, getAllDocumentFormatsFromDocumentEditorBinaryData } =
  createDocumentCodecs({ generateHTML, generateJSON });

let editor: Editor;

const createEditor = (content: string) => {
  editor = new Editor({
    element: document.createElement("div"),
    content,
    extensions: [StarterKit, PageCommentExtension],
  });
  return editor;
};

/** the document position of the first occurrence of text within one block */
const positionOf = (text: string) => {
  let found = -1;
  editor.state.doc.descendants((node, pos) => {
    if (found !== -1 || !node.isTextblock) return;
    const index = node.textContent.indexOf(text);
    // a textblock's content starts one position after the block itself
    if (index !== -1) found = pos + 1 + index;
  });
  if (found === -1) throw new Error(`"${text}" is not in the document`);
  return found;
};

const comment = (text: string, commentId: string) => {
  const from = positionOf(text);
  editor
    .chain()
    .setTextSelection({ from, to: from + text.length })
    .setPageComment(commentId)
    .run();
};

const commentedText = (commentId: string) =>
  findPageCommentRanges(editor.state.doc, commentId)
    .map(({ from, to }) => editor.state.doc.textBetween(from, to))
    .join("|");

afterEach(() => editor?.destroy());

describe("page comment mark", () => {
  it("anchors a thread to the selected text, including in headings", () => {
    createEditor("<h2>Release plan</h2><p>Ship on Friday</p>");

    comment("Release", "c1");
    comment("Friday", "c2");

    expect(commentedText("c1")).toBe("Release");
    expect(commentedText("c2")).toBe("Friday");
    expect(getPageCommentIds(editor.state.doc)).toEqual(new Set(["c1", "c2"]));
  });

  it("does nothing on an empty selection", () => {
    createEditor("<p>text</p>");

    expect(editor.chain().setTextSelection(2).setPageComment("c1").run()).toBe(false);
    expect(getPageCommentIds(editor.state.doc).size).toBe(0);
  });

  it("stays on its text when the document is edited around and inside it", () => {
    createEditor("<p>Ship on Friday please</p>");
    comment("on Friday", "c1");

    editor.commands.insertContentAt(1, "We ");
    editor.commands.insertContentAt(positionOf("Friday"), "next ");

    expect(commentedText("c1")).toBe("on next Friday");
  });

  it("does not grow when typing at its edge", () => {
    createEditor("<p>Ship on Friday</p>");
    comment("Friday", "c1");
    const end = positionOf("Friday") + "Friday".length;

    editor.chain().setTextSelection(end).insertContent("!").run();

    expect(commentedText("c1")).toBe("Friday");
  });

  it("lets two threads overlap", () => {
    createEditor("<p>one two three</p>");

    comment("one two", "c1");
    comment("two three", "c2");

    expect(commentedText("c1")).toBe("one two");
    expect(commentedText("c2")).toBe("two three");
  });

  it("is gone from the document once its text is deleted", () => {
    createEditor("<p>keep drop</p>");
    comment("drop", "c1");
    const from = positionOf("drop");

    editor.commands.deleteRange({ from, to: from + 4 });

    expect(getPageCommentIds(editor.state.doc).has("c1")).toBe(false);
  });

  it("can be removed by id without touching other threads", () => {
    createEditor("<p>one two</p>");
    comment("one two", "c1");
    comment("two", "c2");

    editor.commands.unsetPageComment("c1");

    expect(getPageCommentIds(editor.state.doc)).toEqual(new Set(["c2"]));
    expect(editor.state.doc.textContent).toBe("one two");
  });

  it("cannot be added inside a code block", () => {
    createEditor("<pre><code>const a = 1;</code></pre>");

    comment("const", "c1");

    expect(getPageCommentIds(editor.state.doc).size).toBe(0);
  });

  it("highlights a resolved thread while it is the one being looked at", () => {
    createEditor("<p>alpha</p>");
    comment("alpha", "c1");

    editor.storage.pageComment.resolvedIds = new Set(["c1"]);
    editor.storage.pageComment.activeId = "c1";
    editor.commands.refreshPageCommentDecorations();

    expect(editor.view.dom.querySelector(".page-comment-mark--active")?.textContent).toBe("alpha");
  });

  it("does not carry a comment along when commented text is pasted", () => {
    createEditor("<p>start end</p>");
    comment("start", "c1");
    editor.commands.setTextSelection(positionOf("end") + 3);

    editor.view.pasteHTML('<span data-comment-id="c1">start</span>');

    expect(commentedText("c1")).toBe("start");
    expect(editor.state.doc.textContent).toBe("start endstart");
  });

  it("reports every thread under a click on commented text", () => {
    createEditor("<p>one two three</p>");
    comment("one two", "c1");
    comment("two three", "c2");
    const onClick = vi.fn();
    editor.storage.pageComment.onClick = onClick;
    const target = editor.view.dom.querySelector("span[data-comment-id]") as HTMLElement;
    const event = new MouseEvent("click", { button: 0 });
    Object.defineProperty(event, "target", { value: target });

    editor.view.someProp("handleClick", (handler) => handler(editor.view, positionOf("two") + 1, event));

    expect(onClick).toHaveBeenCalledWith(expect.arrayContaining(["c1", "c2"]));
  });

  it("marks resolved and active threads for styling", () => {
    createEditor("<p>alpha beta</p>");
    comment("alpha", "c1");
    comment("beta", "c2");

    editor.storage.pageComment.resolvedIds = new Set(["c1"]);
    editor.storage.pageComment.activeId = "c2";
    editor.commands.refreshPageCommentDecorations();

    expect(editor.view.dom.querySelector(".page-comment-mark--resolved")?.textContent).toBe("alpha");
    expect(editor.view.dom.querySelector(".page-comment-mark--active")?.textContent).toBe("beta");
  });
});

describe("page comment mark on the server", () => {
  it("survives the HTML -> Y.doc -> HTML round trip the live server does", () => {
    const html =
      '<h1><span data-comment-id="c1">Title</span></h1>' +
      '<p><span data-comment-id="c2">one <span data-comment-id="c3">two</span></span> three</p>';

    const binary = getBinaryDataFromDocumentEditorHTMLString(html);
    const { contentHTML } = getAllDocumentFormatsFromDocumentEditorBinaryData(binary, false);

    expect(contentHTML).toContain('data-comment-id="c1"');
    expect(contentHTML).toContain('data-comment-id="c2"');
    expect(contentHTML).toContain('data-comment-id="c3"');
  });
});

describe("page comment editor ref helpers", () => {
  const refFor = () => getPageCommentRefHelpers(editor);

  it("anchors the selection and returns the selected text", () => {
    createEditor("<h1>Plan</h1><p>Ship on Friday</p>");
    const from = positionOf("Friday");
    editor.commands.setTextSelection({ from, to: from + 6 });

    expect(refFor().addPageCommentToSelection("c1")).toBe("Friday");
    expect(refFor().getPageCommentIds()).toEqual(["c1"]);
  });

  it("returns null where a comment cannot be anchored", () => {
    createEditor("<pre><code>const a = 1;</code></pre>");
    editor.commands.setTextSelection({ from: 1, to: 6 });

    expect(refFor().addPageCommentToSelection("c1")).toBeNull();
  });

  it("reports anchored ids now and again when they change", () => {
    createEditor("<p>keep drop</p>");
    comment("drop", "c1");
    const seen: string[][] = [];
    const unsubscribe = refFor().onPageCommentIdsChange((ids) => seen.push(ids));
    const from = positionOf("drop");

    editor.commands.deleteRange({ from, to: from + 4 });
    editor.commands.insertContentAt(1, "x");
    unsubscribe();

    // the edit that kept the set unchanged does not report again
    expect(seen).toEqual([["c1"], []]);
  });

  it("only highlights and reports threads the app knows about", () => {
    createEditor("<p>alpha beta</p>");
    comment("alpha", "known");
    comment("beta", "abandoned-draft");
    const onClick = vi.fn();
    refFor().setPageCommentHandlers({ onClick, onCreateFromSelection: null });

    refFor().setPageCommentState({ activeId: null, resolvedIds: [], threadIds: ["known"] });
    const draft = [...editor.view.dom.querySelectorAll("span[data-comment-id]")].find(
      (span) => span.textContent === "beta"
    ) as HTMLElement;
    const event = new MouseEvent("click", { button: 0 });
    Object.defineProperty(event, "target", { value: draft });
    editor.view.someProp("handleClick", (handler) => handler(editor.view, positionOf("beta") + 1, event));

    expect(editor.view.dom.querySelector(".page-comment-mark--open")?.textContent).toBe("alpha");
    expect(onClick).not.toHaveBeenCalled();
  });

  it("does nothing on an editor without the comment mark", () => {
    editor = new Editor({ element: document.createElement("div"), content: "<p>x</p>", extensions: [StarterKit] });

    expect(getPageCommentRefHelpers(editor).addPageCommentToSelection("c1")).toBeNull();
    expect(getPageCommentRefHelpers(editor).getPageCommentIds()).toEqual([]);
  });
});
