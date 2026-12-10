/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { unset, set } from "lodash-es";
import { makeObservable, observable, runInAction, action, reaction, computed } from "mobx";
import { computedFn } from "mobx-utils";
// types
import { EUserPermissions } from "@plane/constants";
import type { TPage, TPageFilters, TPageNavigationTabs } from "@plane/types";
import type { TPageReorderPayload, TPageTree } from "@plane/utils";
import { EUserProjectRoles } from "@plane/types";
// helpers
import {
  buildPageTree,
  buildProjectPageTree,
  filterPagesByPageType,
  getPageDescendantIds,
  getPageName,
  orderPages,
  shouldFilterPage,
  sortPagesManually,
} from "@plane/utils";
// plane web constants
// plane web store
// services
import { ProjectPageService } from "@/services/page";
// store
import type { CoreRootStore } from "../root.store";
import type { TProjectPage } from "./project-page";
import { ProjectPage } from "./project-page";

type TLoader = "init-loader" | "mutation-loader" | undefined;

type TError = { title: string; description: string };

export const ROLE_PERMISSIONS_TO_CREATE_PAGE = [
  EUserPermissions.ADMIN,
  EUserPermissions.MEMBER,
  EUserProjectRoles.ADMIN,
  EUserProjectRoles.MEMBER,
];

export interface IProjectPageStore {
  // observables
  loader: TLoader;
  data: Record<string, TProjectPage>; // pageId => Page
  error: TError | undefined;
  filters: TPageFilters;
  // computed
  isAnyPageAvailable: boolean;
  canCurrentUserCreatePage: boolean;
  // helper actions
  getCurrentProjectPageIdsByTab: (pageType: TPageNavigationTabs) => string[] | undefined;
  getCurrentProjectPageIds: (projectId: string) => string[];
  getCurrentProjectFilteredPageIdsByTab: (pageType: TPageNavigationTabs) => string[] | undefined;
  getCurrentProjectFilteredPageTreeByTab: (pageType: TPageNavigationTabs) => TPageTree | undefined;
  getPageDescendantIds: (pageId: string) => Set<string>;
  getProjectPageTree: (projectId: string) => TPageTree;
  sidebarTreeStateByProjectId: Record<string, "loading" | "loaded" | "error" | undefined>;
  fetchProjectPagesForSidebar: (workspaceSlug: string, projectId: string) => Promise<void>;
  getPageById: (pageId: string) => TProjectPage | undefined;
  updateFilters: <T extends keyof TPageFilters>(filterKey: T, filterValue: TPageFilters[T]) => void;
  clearAllFilters: () => void;
  // actions
  fetchPagesList: (
    workspaceSlug: string,
    projectId: string,
    pageType?: TPageNavigationTabs
  ) => Promise<TPage[] | undefined>;
  fetchPageDetails: (
    workspaceSlug: string,
    projectId: string,
    pageId: string,
    options?: { trackVisit?: boolean }
  ) => Promise<TPage | undefined>;
  createPage: (pageData: Partial<TPage>, targetProjectId?: string) => Promise<TPage | undefined>;
  removePage: (params: { pageId: string; shouldSync?: boolean; projectId?: string }) => Promise<void>;
  setSubtreeArchivedAt: (pageId: string, archivedAt: string | null) => void;
  reorderPage: (pageId: string, payload: TPageReorderPayload, projectId?: string) => Promise<void>;
  movePage: (workspaceSlug: string, projectId: string, pageId: string, newProjectId: string) => Promise<void>;
}

export class ProjectPageStore implements IProjectPageStore {
  // observables
  loader: TLoader = "init-loader";
  data: Record<string, TProjectPage> = {}; // pageId => Page
  error: TError | undefined = undefined;
  sidebarTreeStateByProjectId: Record<string, "loading" | "loaded" | "error" | undefined> = {};
  filters: TPageFilters = {
    searchQuery: "",
    // the shared drag-and-drop order; other sorts are a per-viewer choice
    sortKey: "manual",
    sortBy: "asc",
  };
  // service
  service: ProjectPageService;
  rootStore: CoreRootStore;

  constructor(private store: CoreRootStore) {
    makeObservable(this, {
      // observables
      loader: observable.ref,
      data: observable,
      error: observable,
      sidebarTreeStateByProjectId: observable,
      filters: observable,
      // computed
      isAnyPageAvailable: computed,
      canCurrentUserCreatePage: computed,
      // helper actions
      updateFilters: action,
      clearAllFilters: action,
      // actions
      fetchPagesList: action,
      fetchPageDetails: action,
      createPage: action,
      removePage: action,
      setSubtreeArchivedAt: action,
      reorderPage: action,
      fetchProjectPagesForSidebar: action,
      movePage: action,
    });
    this.rootStore = store;
    // service
    this.service = new ProjectPageService();
    // initialize display filters of the current project
    reaction(
      () => this.store.router.projectId,
      (projectId) => {
        if (!projectId) return;
        this.filters.searchQuery = "";
      }
    );
  }

  /**
   * @description check if any page is available
   */
  get isAnyPageAvailable() {
    if (this.loader) return true;
    return Object.keys(this.data).length > 0;
  }

  /**
   * @description returns true if the current logged in user can create a page
   */
  get canCurrentUserCreatePage() {
    const { workspaceSlug, projectId } = this.store.router;
    const currentUserProjectRole = this.store.user.permission.getProjectRoleByWorkspaceSlugAndProjectId(
      workspaceSlug?.toString() || "",
      projectId?.toString() || ""
    );
    return !!currentUserProjectRole && ROLE_PERMISSIONS_TO_CREATE_PAGE.includes(currentUserProjectRole);
  }

  /**
   * @description get the current project page ids based on the pageType
   * @param {TPageNavigationTabs} pageType
   */
  getCurrentProjectPageIdsByTab = computedFn((pageType: TPageNavigationTabs) => {
    const { projectId } = this.store.router;
    if (!projectId) return undefined;
    // helps to filter pages based on the pageType
    let pagesByType = filterPagesByPageType(pageType, Object.values(this?.data || {}));
    pagesByType = pagesByType.filter((p) => p.project_ids?.includes(projectId));

    const pages = (pagesByType.map((page) => page.id) as string[]) || undefined;

    return pages ?? undefined;
  });

  /**
   * @description get the current project page ids
   * @param {string} projectId
   */
  getCurrentProjectPageIds = computedFn((projectId: string) => {
    if (!projectId) return [];
    const pages = Object.values(this?.data || {}).filter((page) => page.project_ids?.includes(projectId));
    return pages.map((page) => page.id) as string[];
  });

  /**
   * @description get the current project filtered page ids based on the pageType
   * @param {TPageNavigationTabs} pageType
   */
  getCurrentProjectFilteredPageIdsByTab = computedFn((pageType: TPageNavigationTabs) => {
    const { projectId } = this.store.router;
    if (!projectId) return undefined;

    // helps to filter pages based on the pageType
    const pagesByType = filterPagesByPageType(pageType, Object.values(this?.data || {}));
    let filteredPages = pagesByType.filter(
      (p) =>
        p.project_ids?.includes(projectId) &&
        getPageName(p.name).toLowerCase().includes(this.filters.searchQuery.toLowerCase()) &&
        shouldFilterPage(p, this.filters.filters)
    );
    filteredPages = orderPages(filteredPages, this.filters.sortKey, this.filters.sortBy);

    const pages = (filteredPages.map((page) => page.id) as string[]) || undefined;

    return pages ?? undefined;
  });

  /**
   * @description the filtered pages of the current project grouped into a tree. A page whose
   * parent is not in the filtered list (hidden, in another tab, or not matching the search)
   * is shown at the top level.
   * @param {TPageNavigationTabs} pageType
   */
  getCurrentProjectFilteredPageTreeByTab = computedFn((pageType: TPageNavigationTabs) => {
    const pageIds = this.getCurrentProjectFilteredPageIdsByTab(pageType);
    if (!pageIds) return undefined;
    return buildPageTree(pageIds.map((id) => ({ id, parent: this.data[id]?.parent })));
  });

  /**
   * @description one project's active page tree in the shared manual order, whatever the Pages
   * list is filtered or sorted by; used by the sidebar
   * @param {string} projectId
   */
  getProjectPageTree = computedFn((projectId: string) => buildProjectPageTree(Object.values(this.data), projectId));

  /**
   * @description load a project's pages for its tree in the sidebar. They go into the same
   * store as the Pages list, so both show one order and every change, but this does not touch
   * the list's loader (the list may be showing another project). Pages of the project that the
   * server no longer returns (deleted, moved, or made private by someone else) are dropped.
   * @param {string} workspaceSlug
   * @param {string} projectId
   */
  fetchProjectPagesForSidebar = async (workspaceSlug: string, projectId: string) => {
    if (this.sidebarTreeStateByProjectId[projectId] === "loading") return;
    runInAction(() => set(this.sidebarTreeStateByProjectId, [projectId], "loading"));
    try {
      const pages = await this.service.fetchAll(workspaceSlug, projectId);
      runInAction(() => {
        const returnedIds = new Set(pages.map((page) => page.id));
        Object.values(this.data).forEach((page) => {
          const onlyInThisProject = page.project_ids?.length === 1 && page.project_ids[0] === projectId;
          if (page.id && onlyInThisProject && !returnedIds.has(page.id)) unset(this.data, [page.id]);
        });
        this.mergePages(pages);
        set(this.sidebarTreeStateByProjectId, [projectId], "loaded");
      });
    } catch (error) {
      runInAction(() => set(this.sidebarTreeStateByProjectId, [projectId], "error"));
      throw error;
    }
  };

  /** adds new pages and refreshes known ones, keeping a name that may be mid-edit */
  private mergePages = (pages: TPage[]) => {
    for (const page of pages) {
      if (!page?.id) continue;
      const existingPage = this.getPageById(page.id);
      if (existingPage) {
        const { name: _name, ...otherFields } = page;
        existingPage.mutateProperties(otherFields, false);
      } else set(this.data, [page.id], new ProjectPage(this.store, page));
    }
  };

  /**
   * @description ids of every loaded page below the given page
   * @param {string} pageId
   */
  getPageDescendantIds = (pageId: string) => getPageDescendantIds(pageId, Object.values(this.data));

  /**
   * @description mirror the server, which archives or restores a page together with its subpages
   * @param {string} pageId
   * @param {string | null} archivedAt
   */
  setSubtreeArchivedAt = (pageId: string, archivedAt: string | null) => {
    runInAction(() => {
      this.getPageDescendantIds(pageId).forEach((descendantId) => {
        const descendant = this.data[descendantId];
        if (descendant) descendant.archived_at = archivedAt;
      });
    });
  };

  /**
   * @description move a page in the shared manual order. Shown at once; the server decides the
   * exact sort_order (it also counts pages this user cannot see), and a refusal puts it back.
   * @param {string} pageId
   * @param {TPageReorderPayload} payload
   * @param {string} projectId the project whose tree it is moved in; defaults to the one open
   */
  reorderPage = async (pageId: string, payload: TPageReorderPayload, projectIdOverride?: string) => {
    const { workspaceSlug } = this.store.router;
    const projectId = projectIdOverride ?? this.store.router.projectId;
    const page = this.data[pageId];
    if (!workspaceSlug || !projectId || !page) return;

    const previous = { parent: page.parent, sort_order: page.sort_order };
    // provisional position among the loaded siblings until the server answers
    const siblings = sortPagesManually(
      Object.values(this.data).filter(
        (other) =>
          other.id !== pageId && (other.parent ?? null) === payload.parent && other.project_ids?.includes(projectId)
      )
    );
    const afterIndex = payload.after ? siblings.findIndex((other) => other.id === payload.after) : -1;
    const before = siblings[afterIndex]?.sort_order;
    const after = siblings[afterIndex + 1]?.sort_order;
    const provisional =
      before === undefined && after === undefined
        ? (page.sort_order ?? 0)
        : before === undefined
          ? (after ?? 0) - 1
          : after === undefined
            ? before + 1
            : (before + after) / 2;
    runInAction(() => {
      page.parent = payload.parent;
      page.sort_order = provisional;
    });

    try {
      const result = await this.service.reorder(workspaceSlug, projectId, pageId, payload);
      runInAction(() => {
        page.parent = result.parent ?? null;
        page.sort_order = result.sort_order;
      });
      // the server renumbered the group (same order, new numbers): reload the siblings
      if (result.renumbered) await this.fetchPagesList(workspaceSlug, projectId);
    } catch (error) {
      runInAction(() => {
        page.parent = previous.parent;
        page.sort_order = previous.sort_order;
      });
      throw error;
    }
  };

  /**
   * @description get the page store by id
   * @param {string} pageId
   */
  getPageById = computedFn((pageId: string) => this.data?.[pageId] || undefined);

  updateFilters = <T extends keyof TPageFilters>(filterKey: T, filterValue: TPageFilters[T]) => {
    runInAction(() => {
      set(this.filters, [filterKey], filterValue);
    });
  };

  /**
   * @description clear all the filters
   */
  clearAllFilters = () =>
    runInAction(() => {
      set(this.filters, ["filters"], {});
    });

  /**
   * @description fetch all the pages
   */
  fetchPagesList = async (workspaceSlug: string, projectId: string, pageType?: TPageNavigationTabs) => {
    try {
      if (!workspaceSlug || !projectId) return undefined;

      const currentPageIds = pageType ? this.getCurrentProjectPageIdsByTab(pageType) : undefined;
      runInAction(() => {
        this.loader = currentPageIds && currentPageIds.length > 0 ? `mutation-loader` : `init-loader`;
        this.error = undefined;
      });

      const pages = await this.service.fetchAll(workspaceSlug, projectId);
      runInAction(() => {
        this.mergePages(pages);
        this.loader = undefined;
      });

      return pages;
    } catch (error) {
      runInAction(() => {
        this.loader = undefined;
        this.error = {
          title: "Failed",
          description: "Failed to fetch the pages, Please try again later.",
        };
      });
      throw error;
    }
  };

  /**
   * @description fetch the details of a page
   * @param {string} pageId
   */
  fetchPageDetails = async (...args: Parameters<IProjectPageStore["fetchPageDetails"]>) => {
    const [workspaceSlug, projectId, pageId, options] = args;
    const { trackVisit } = options || {};
    try {
      if (!workspaceSlug || !projectId || !pageId) return undefined;

      const currentPageId = this.getPageById(pageId);
      runInAction(() => {
        this.loader = currentPageId ? `mutation-loader` : `init-loader`;
        this.error = undefined;
      });

      const page = await this.service.fetchById(workspaceSlug, projectId, pageId, trackVisit ?? true);

      runInAction(() => {
        if (page?.id) {
          const pageInstance = this.getPageById(page.id);
          if (pageInstance) {
            pageInstance.mutateProperties(page, false);
          } else {
            set(this.data, [page.id], new ProjectPage(this.store, page));
          }
        }
        this.loader = undefined;
      });

      return page;
    } catch (error) {
      runInAction(() => {
        this.loader = undefined;
        this.error = {
          title: "Failed",
          description: "Failed to fetch the page, Please try again later.",
        };
      });
      throw error;
    }
  };

  /**
   * @description create a page
   * @param {Partial<TPage>} pageData
   */
  createPage = async (pageData: Partial<TPage>, targetProjectId?: string) => {
    try {
      const { workspaceSlug, projectId: routeProjectId } = this.store.router;
      // the sidebar can add a page to a project other than the one on screen
      const projectId = targetProjectId ?? routeProjectId;
      if (!workspaceSlug || !projectId) return undefined;

      runInAction(() => {
        this.loader = "mutation-loader";
        this.error = undefined;
      });

      const page = await this.service.create(workspaceSlug, projectId, pageData);
      runInAction(() => {
        if (page?.id) set(this.data, [page.id], new ProjectPage(this.store, page));
        this.loader = undefined;
      });

      return page;
    } catch (error) {
      runInAction(() => {
        this.loader = undefined;
        this.error = {
          title: "Failed",
          description: "Failed to create a page, Please try again later.",
        };
      });
      throw error;
    }
  };

  /**
   * @description delete a page
   * @param {string} pageId
   * @param {string} projectId the page's project; defaults to the one open (the sidebar can delete elsewhere)
   */
  removePage = async ({
    pageId,
    shouldSync: _shouldSync = true,
    projectId: projectIdOverride,
  }: {
    pageId: string;
    shouldSync?: boolean;
    projectId?: string;
  }) => {
    try {
      const { workspaceSlug } = this.store.router;
      const projectId = projectIdOverride ?? this.store.router.projectId;
      if (!workspaceSlug || !projectId || !pageId) return undefined;

      await this.service.remove(workspaceSlug, projectId, pageId);
      runInAction(() => {
        // the server moves the subpages of a deleted page to the top level
        Object.values(this.data).forEach((page) => {
          if (page.parent === pageId) page.parent = null;
        });
        unset(this.data, [pageId]);
        if (this.rootStore.favorite.entityMap[pageId]) this.rootStore.favorite.removeFavoriteFromStore(pageId);
      });
    } catch (error) {
      runInAction(() => {
        this.loader = undefined;
        this.error = {
          title: "Failed",
          description: "Failed to delete a page, Please try again later.",
        };
      });
      throw error;
    }
  };

  /**
   * @description move a page to a new project
   * @param {string} workspaceSlug
   * @param {string} projectId
   * @param {string} pageId
   * @param {string} newProjectId
   */
  movePage = async (workspaceSlug: string, projectId: string, pageId: string, newProjectId: string) => {
    try {
      await this.service.move(workspaceSlug, projectId, pageId, newProjectId);
      runInAction(() => {
        unset(this.data, [pageId]);
      });
    } catch (error) {
      console.error("Unable to move page", error);
      throw error;
    }
  };
}
