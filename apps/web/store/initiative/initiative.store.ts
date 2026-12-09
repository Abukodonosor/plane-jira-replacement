/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { set, unset } from "lodash-es";
import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
// plane imports
import type { TInitiative, TInitiativeEpic, TInitiativePayload, TInitiativeProject } from "@plane/types";
// services
import { InitiativeService } from "@/services/initiative.service";

export interface IInitiativeStore {
  // observables
  initiativeMap: Record<string, TInitiative>; // initiativeId => initiative
  initiativeIdsBySlug: Record<string, string[] | undefined>; // workspaceSlug => ids, newest first
  projectsByInitiativeId: Record<string, TInitiativeProject[] | undefined>;
  epicsByInitiativeId: Record<string, TInitiativeEpic[] | undefined>;
  // helpers
  getInitiativeById: (initiativeId: string) => TInitiative | undefined;
  getWorkspaceInitiatives: (workspaceSlug: string) => TInitiative[] | undefined;
  searchEpics: (workspaceSlug: string, initiativeId: string, search: string) => Promise<TInitiativeEpic[]>;
  // actions
  fetchInitiatives: (workspaceSlug: string) => Promise<TInitiative[]>;
  fetchInitiative: (workspaceSlug: string, initiativeId: string) => Promise<TInitiative>;
  fetchLinks: (workspaceSlug: string, initiativeId: string) => Promise<void>;
  createInitiative: (workspaceSlug: string, payload: TInitiativePayload) => Promise<TInitiative>;
  updateInitiative: (workspaceSlug: string, initiativeId: string, payload: TInitiativePayload) => Promise<TInitiative>;
  deleteInitiative: (workspaceSlug: string, initiativeId: string) => Promise<void>;
  linkProject: (workspaceSlug: string, initiativeId: string, projectId: string) => Promise<void>;
  unlinkProject: (workspaceSlug: string, initiativeId: string, projectId: string) => Promise<void>;
  linkEpic: (workspaceSlug: string, initiativeId: string, epicId: string) => Promise<void>;
  unlinkEpic: (workspaceSlug: string, initiativeId: string, epicId: string) => Promise<void>;
}

export class InitiativeStore implements IInitiativeStore {
  initiativeMap: Record<string, TInitiative> = {};
  initiativeIdsBySlug: Record<string, string[] | undefined> = {};
  projectsByInitiativeId: Record<string, TInitiativeProject[] | undefined> = {};
  epicsByInitiativeId: Record<string, TInitiativeEpic[] | undefined> = {};
  // service
  private service = new InitiativeService();

  constructor() {
    makeObservable(this, {
      initiativeMap: observable,
      initiativeIdsBySlug: observable,
      projectsByInitiativeId: observable,
      epicsByInitiativeId: observable,
      fetchInitiatives: action,
      fetchInitiative: action,
      fetchLinks: action,
      createInitiative: action,
      updateInitiative: action,
      deleteInitiative: action,
      linkProject: action,
      unlinkProject: action,
      linkEpic: action,
      unlinkEpic: action,
    });
  }

  getInitiativeById = computedFn((initiativeId: string) => this.initiativeMap[initiativeId]);

  getWorkspaceInitiatives = computedFn((workspaceSlug: string) => {
    const ids = this.initiativeIdsBySlug[workspaceSlug];
    if (!ids) return undefined;
    return ids.map((id) => this.initiativeMap[id]).filter((initiative): initiative is TInitiative => !!initiative);
  });

  searchEpics = (workspaceSlug: string, initiativeId: string, search: string) =>
    this.service.searchEpics(workspaceSlug, initiativeId, search);

  fetchInitiatives = async (workspaceSlug: string) => {
    const initiatives = await this.service.list(workspaceSlug);
    runInAction(() => {
      initiatives.forEach((initiative) => set(this.initiativeMap, [initiative.id], initiative));
      set(
        this.initiativeIdsBySlug,
        [workspaceSlug],
        initiatives.map((initiative) => initiative.id)
      );
    });
    return initiatives;
  };

  fetchInitiative = async (workspaceSlug: string, initiativeId: string) => {
    const initiative = await this.service.retrieve(workspaceSlug, initiativeId);
    runInAction(() => set(this.initiativeMap, [initiative.id], initiative));
    return initiative;
  };

  fetchLinks = async (workspaceSlug: string, initiativeId: string) => {
    const [projects, epics] = await Promise.all([
      this.service.listProjects(workspaceSlug, initiativeId),
      this.service.listEpics(workspaceSlug, initiativeId),
    ]);
    runInAction(() => {
      set(this.projectsByInitiativeId, [initiativeId], projects);
      set(this.epicsByInitiativeId, [initiativeId], epics);
    });
  };

  createInitiative = async (workspaceSlug: string, payload: TInitiativePayload) => {
    const initiative = await this.service.create(workspaceSlug, payload);
    runInAction(() => {
      set(this.initiativeMap, [initiative.id], initiative);
      const ids = this.initiativeIdsBySlug[workspaceSlug];
      if (ids) ids.unshift(initiative.id);
    });
    return initiative;
  };

  updateInitiative = async (workspaceSlug: string, initiativeId: string, payload: TInitiativePayload) => {
    const initiative = await this.service.update(workspaceSlug, initiativeId, payload);
    runInAction(() => set(this.initiativeMap, [initiative.id], initiative));
    return initiative;
  };

  deleteInitiative = async (workspaceSlug: string, initiativeId: string) => {
    await this.service.remove(workspaceSlug, initiativeId);
    runInAction(() => {
      const ids = this.initiativeIdsBySlug[workspaceSlug];
      if (ids)
        set(
          this.initiativeIdsBySlug,
          [workspaceSlug],
          ids.filter((id) => id !== initiativeId)
        );
      unset(this.initiativeMap, [initiativeId]);
      unset(this.projectsByInitiativeId, [initiativeId]);
      unset(this.epicsByInitiativeId, [initiativeId]);
    });
  };

  /** A link changes the initiative's ids and progress too, so both are reloaded from the server. */
  private refresh = async (workspaceSlug: string, initiativeId: string) => {
    await Promise.all([
      this.fetchInitiative(workspaceSlug, initiativeId),
      this.fetchLinks(workspaceSlug, initiativeId),
    ]);
  };

  linkProject = async (workspaceSlug: string, initiativeId: string, projectId: string) => {
    await this.service.linkProject(workspaceSlug, initiativeId, projectId);
    await this.refresh(workspaceSlug, initiativeId);
  };

  unlinkProject = async (workspaceSlug: string, initiativeId: string, projectId: string) => {
    await this.service.unlinkProject(workspaceSlug, initiativeId, projectId);
    await this.refresh(workspaceSlug, initiativeId);
  };

  linkEpic = async (workspaceSlug: string, initiativeId: string, epicId: string) => {
    await this.service.linkEpic(workspaceSlug, initiativeId, epicId);
    await this.refresh(workspaceSlug, initiativeId);
  };

  unlinkEpic = async (workspaceSlug: string, initiativeId: string, epicId: string) => {
    await this.service.unlinkEpic(workspaceSlug, initiativeId, epicId);
    await this.refresh(workspaceSlug, initiativeId);
  };
}
