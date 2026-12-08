/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { set, unset } from "lodash-es";
import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
// plane imports
import type {
  TPageComment,
  TPageCommentActivity,
  TPageCommentMentionable,
  TPageCommentCreatePayload,
  TPageCommentEdit,
  TPageCommentUpdatePayload,
} from "@plane/types";
import type { TPageCommentThread, TPageCommentThreadFilter } from "@plane/utils";
import { filterPageCommentThreads, groupPageCommentThreads } from "@plane/utils";
// services
import { ProjectPageCommentService } from "@/services/page";
// store
import type { CoreRootStore } from "../root.store";

/** An inline thread being written: its mark is already in the page, the comment is not posted yet. */
export type TPageCommentDraftAnchor = { anchorId: string; text: string };

export interface IPageCommentStore {
  // observables
  commentsByPageId: Record<string, Record<string, TPageComment>>; // pageId => commentId => comment
  isLoadingByPageId: Record<string, boolean>;
  activeThreadIdByPageId: Record<string, string | null>;
  filter: TPageCommentThreadFilter;
  /** comment mark ids currently in each page's document, once the editor reported them */
  anchoredIdsByPageId: Record<string, string[] | undefined>;
  draftAnchorByPageId: Record<string, TPageCommentDraftAnchor | null>;
  // helpers
  getThreads: (pageId: string) => TPageCommentThread[];
  getFilteredThreads: (pageId: string, anchoredIds?: Set<string>) => TPageCommentThread[];
  getThreadIdByAnchorId: (pageId: string, anchorId: string) => string | undefined;
  getThreadCounts: (pageId: string) => { open: number; resolved: number };
  mentionableByPageId: Record<string, TPageCommentMentionable[] | undefined>;
  fetchMentionable: (pageId: string) => Promise<TPageCommentMentionable[]>;
  fetchActivity: (pageId: string, threadId: string) => Promise<TPageCommentActivity[]>;
  // actions
  setFilter: (filter: TPageCommentThreadFilter) => void;
  setActiveThread: (pageId: string, threadId: string | null) => void;
  setAnchoredIds: (pageId: string, anchorIds: string[]) => void;
  setDraftAnchor: (pageId: string, draft: TPageCommentDraftAnchor | null) => void;
  fetchComments: (pageId: string) => Promise<void>;
  createComment: (pageId: string, payload: TPageCommentCreatePayload) => Promise<TPageComment>;
  updateComment: (pageId: string, commentId: string, payload: TPageCommentUpdatePayload) => Promise<void>;
  removeComment: (pageId: string, commentId: string) => Promise<void>;
  resolveThread: (pageId: string, threadId: string) => Promise<void>;
  reopenThread: (pageId: string, threadId: string) => Promise<void>;
  fetchHistory: (pageId: string, commentId: string) => Promise<TPageCommentEdit[]>;
}

export class PageCommentStore implements IPageCommentStore {
  commentsByPageId: Record<string, Record<string, TPageComment>> = {};
  isLoadingByPageId: Record<string, boolean> = {};
  activeThreadIdByPageId: Record<string, string | null> = {};
  filter: TPageCommentThreadFilter = "open";
  anchoredIdsByPageId: Record<string, string[] | undefined> = {};
  draftAnchorByPageId: Record<string, TPageCommentDraftAnchor | null> = {};
  mentionableByPageId: Record<string, TPageCommentMentionable[] | undefined> = {};
  // service
  private service = new ProjectPageCommentService();

  constructor(private store: CoreRootStore) {
    makeObservable(this, {
      commentsByPageId: observable,
      isLoadingByPageId: observable,
      activeThreadIdByPageId: observable,
      filter: observable.ref,
      anchoredIdsByPageId: observable,
      draftAnchorByPageId: observable,
      mentionableByPageId: observable,
      setFilter: action,
      setActiveThread: action,
      setAnchoredIds: action,
      setDraftAnchor: action,
      fetchComments: action,
      createComment: action,
      updateComment: action,
      removeComment: action,
      resolveThread: action,
      reopenThread: action,
    });
  }

  /** the server checks access against the project in the URL, so use the one being viewed */
  private get route() {
    const { workspaceSlug, projectId } = this.store.router;
    if (!workspaceSlug || !projectId) throw new Error("Missing workspace or project.");
    return { workspaceSlug, projectId };
  }

  private setComment = (pageId: string, comment: TPageComment) => {
    set(this.commentsByPageId, [pageId, comment.id], comment);
  };

  // computedFn caches by argument list and needs the same number of arguments on every call
  getThreads = computedFn((pageId: string) =>
    groupPageCommentThreads(Object.values(this.commentsByPageId[pageId] ?? {}))
  );

  // uncached: a page has few comments, and the anchored ids change with every edit anyway
  getFilteredThreads = (pageId: string, anchoredIds?: Set<string>) =>
    filterPageCommentThreads(
      groupPageCommentThreads(Object.values(this.commentsByPageId[pageId] ?? {}), anchoredIds),
      this.filter
    );

  getThreadIdByAnchorId = computedFn(
    (pageId: string, anchorId: string) =>
      Object.values(this.commentsByPageId[pageId] ?? {}).find((comment) => comment.anchor_id === anchorId)?.id
  );

  getThreadCounts = computedFn((pageId: string) => {
    const threads = this.getThreads(pageId);
    const resolved = threads.filter((thread) => thread.isResolved).length;
    return { open: threads.length - resolved, resolved };
  });

  /** who the mention picker offers on a page; loaded once per page, when first needed */
  fetchMentionable = async (pageId: string) => {
    const cached = this.mentionableByPageId[pageId];
    if (cached) return cached;
    const { workspaceSlug, projectId } = this.route;
    const people = await this.service.fetchMentionable(workspaceSlug, projectId, pageId);
    runInAction(() => set(this.mentionableByPageId, [pageId], people));
    return people;
  };

  fetchActivity = async (pageId: string, threadId: string) => {
    const { workspaceSlug, projectId } = this.route;
    return this.service.fetchActivity(workspaceSlug, projectId, pageId, threadId);
  };

  setFilter = (filter: TPageCommentThreadFilter) => {
    this.filter = filter;
  };

  setActiveThread = (pageId: string, threadId: string | null) => {
    set(this.activeThreadIdByPageId, [pageId], threadId);
  };

  setAnchoredIds = (pageId: string, anchorIds: string[]) => {
    set(this.anchoredIdsByPageId, [pageId], anchorIds);
  };

  setDraftAnchor = (pageId: string, draft: TPageCommentDraftAnchor | null) => {
    set(this.draftAnchorByPageId, [pageId], draft);
  };

  fetchComments = async (pageId: string) => {
    const { workspaceSlug, projectId } = this.route;
    runInAction(() => set(this.isLoadingByPageId, [pageId], true));
    try {
      const comments = await this.service.fetchAll(workspaceSlug, projectId, pageId);
      runInAction(() => {
        set(this.commentsByPageId, [pageId], Object.fromEntries(comments.map((comment) => [comment.id, comment])));
      });
    } finally {
      runInAction(() => set(this.isLoadingByPageId, [pageId], false));
    }
  };

  createComment = async (pageId: string, payload: TPageCommentCreatePayload) => {
    const { workspaceSlug, projectId } = this.route;
    const comment = await this.service.create(workspaceSlug, projectId, pageId, payload);
    runInAction(() => this.setComment(pageId, comment));
    return comment;
  };

  updateComment = async (pageId: string, commentId: string, payload: TPageCommentUpdatePayload) => {
    const { workspaceSlug, projectId } = this.route;
    const comment = await this.service.update(workspaceSlug, projectId, pageId, commentId, payload);
    runInAction(() => this.setComment(pageId, comment));
  };

  removeComment = async (pageId: string, commentId: string) => {
    const { workspaceSlug, projectId } = this.route;
    await this.service.remove(workspaceSlug, projectId, pageId, commentId);
    runInAction(() => {
      const comments = this.commentsByPageId[pageId] ?? {};
      const comment = comments[commentId];
      if (!comment) return;
      const hasReplies = Object.values(comments).some((other) => other.parent === commentId);
      // mirror the server: a thread starter with replies stays as a removed placeholder
      if (!comment.parent && hasReplies) {
        this.setComment(pageId, { ...comment, is_removed: true, comment_html: "", comment_json: {}, actor: null });
        return;
      }
      unset(this.commentsByPageId, [pageId, commentId]);
      const root = comment.parent ? comments[comment.parent] : undefined;
      if (root?.is_removed && !Object.values(comments).some((other) => other.parent === root.id)) {
        unset(this.commentsByPageId, [pageId, root.id]);
      }
    });
  };

  resolveThread = async (pageId: string, threadId: string) => {
    const { workspaceSlug, projectId } = this.route;
    const comment = await this.service.resolve(workspaceSlug, projectId, pageId, threadId);
    runInAction(() => this.setComment(pageId, comment));
  };

  reopenThread = async (pageId: string, threadId: string) => {
    const { workspaceSlug, projectId } = this.route;
    const comment = await this.service.reopen(workspaceSlug, projectId, pageId, threadId);
    runInAction(() => this.setComment(pageId, comment));
  };

  fetchHistory = async (pageId: string, commentId: string) => {
    const { workspaceSlug, projectId } = this.route;
    return this.service.fetchHistory(workspaceSlug, projectId, pageId, commentId);
  };
}
