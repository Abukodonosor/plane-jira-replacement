# Prototype: Move work items and pages between projects (pages also across workspaces)

> Status: Approved for build · Owner: Uros · Last updated: 2026-12-16

> **Scope (clarified by Uros, 2026-12-16):** we never move or merge a _workspace_. The unit of a
> move is one work item or one page (with its sub-items / child pages), and the picker always ends
> on a **target project**. Work items move between projects **of the same workspace** only; pages
> may also move to a project **in another workspace**.

## 1. Problem

Work items and pages are stuck in the project they were created in. Teams split, merge and
re-home work all the time; today the only option is copy-and-delete, which loses comments,
attachments, history and links. Jira users expect "Move".

## 2. Done when

- A **Move to…** action exists on work items (list/kanban menus, detail/peek header) and pages
  (list item and page header), opening a picker that ends on a **target project** (work items: projects
  of the current workspace; pages: workspace, then project) and a **preview**
  computed by the server: new key, what is mapped, what is dropped.
- Permission is checked **server-side on both source and target**, including private pages and guests.
- The move runs in **one DB transaction**; any failure leaves nothing changed.
- A work item gets a **new key** in the target; the old key/URL redirects **only** for users who can
  see the item in its new place (everyone else gets the same 404 as for a missing item).
- Sub-items and child pages move along; comments, attachments, images and history are kept.
- State and labels are mapped **by name** with a fallback; assignees without target access are removed;
  cycle, module, relations, parent, estimate, intake and initiative links that can't carry over are
  dropped and **listed in the preview**.
- Unit + contract tests (incl. permission denials and rollback); tests and lint green.

## 3. Non-goals

- Moving or merging a workspace. Moving **work items to another workspace** (refused by the API).
- Bulk move of many unrelated items in one call (the service takes one root; bulk can loop later).
- Workspace-level (non-project) pages, draft work items, intake triage items (blocked with a message).
- Rewriting links to the item that live inside _other_ documents' HTML (the redirect covers them).
- Moving custom properties beyond the work item type (this fork has none yet besides type).

## 4. Approach

Move **in place**: update `project_id` / `workspace_id` on the root, its descendants and every row
that hangs off them. IDs stay the same, so comments, reactions, activity, versions, attachments and
asset rows simply follow; S3 object keys don't change (access is decided from DB rows, not key paths).

```
POST …/issues/{id}/move/preview/  {target_workspace_slug, target_project_id}  -> plan + fingerprint
POST …/issues/{id}/move/          {… , fingerprint}                           -> moved item (new key)
POST …/pages/{id}/move/preview/   (same shape)                                -> plan + fingerprint
POST …/pages/{id}/move/
GET  /api/workspaces/{slug}/move-targets/      projects of that workspace the user may move into
                                              (workspaces come from the existing /api/users/me/workspaces/)
GET  /api/workspaces/{slug}/moved-items/resolve/?kind=issue&identifier=KEY-12
GET  /api/workspaces/{slug}/moved-items/resolve/?kind=issue|page&project_id=<old>&id=<id>
                                              -> new location, or 404 without access to it
```

One service per kind (`plane/utils/move/issue.py`, `page.py`) builds a **plan** (pure read) and then
**applies** it inside `transaction.atomic()`. Preview and move share the plan code, so the preview is
exactly what happens. The preview returns a fingerprint of the plan; the move recomputes it and
answers **409** if something changed since the preview (e.g. a label was deleted meanwhile).

**Key decisions & trade-offs**

| Decision                                                                                       | Options                                        | Choice & why                                                                                                                                                                                                                                                                                                                                                                       |
| ---------------------------------------------------------------------------------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Move vs copy+delete                                                                            | copy rows / update FKs in place                | In place: keeps IDs, every reference survives, far less code                                                                                                                                                                                                                                                                                                                       |
| Which child rows to touch                                                                      | hand list / introspect `_meta.related_objects` | Explicit table of handlers + a test that fails when a new model references Issue/Page without a handler                                                                                                                                                                                                                                                                            |
| Old key                                                                                        | reuse / reserve                                | Old `IssueSequence` row keeps its number (`issue=NULL`), so the old key is never re-issued and the redirect stays unambiguous                                                                                                                                                                                                                                                      |
| Redirect                                                                                       | rewrite every link / lookup table              | `MovedEntity` table (kind, entity id, old workspace/project, old sequence); resolved on demand, access-checked against the **current** location                                                                                                                                                                                                                                    |
| Who may move a work item                                                                       | delete rule / edit rule                        | Source: ADMIN or MEMBER of the project (same as edit), never GUEST. Target: ADMIN or MEMBER (can create)                                                                                                                                                                                                                                                                           |
| Who may move a page                                                                            | edit rule / archive rule                       | Source: page owner or project ADMIN (same as archive/delete); private page: owner only. Target: ADMIN or MEMBER. Guests never                                                                                                                                                                                                                                                      |
| Child pages you can't see                                                                      | block / leave behind                           | Private child pages owned by someone else stay in the source and become top-level; preview says "some sub-pages stay" without names or counts                                                                                                                                                                                                                                      |
| State mapping                                                                                  | name only / name → group → default             | Same name (case-insensitive) → first state of the same group → target default                                                                                                                                                                                                                                                                                                      |
| Labels                                                                                         | create missing / drop                          | Same name in target project (or workspace label) else drop and list; creating labels silently would pollute the target                                                                                                                                                                                                                                                             |
| Assignees / subscribers                                                                        | keep / remove                                  | Keep only active target members (assignees: role ≥ MEMBER, as the issue serializer requires); others removed and listed                                                                                                                                                                                                                                                            |
| Relations                                                                                      | keep / drop                                    | Kept: work items only move within their workspace, and relations may cross projects                                                                                                                                                                                                                                                                                                |
| Page to another workspace                                                                      | copy / move in place                           | In place, like within a workspace, plus every workspace-scoped row of the page tree (page, project link, labels, comments and their mentions/edits/events, versions, logs, assets) is re-pointed. Workspace labels are mapped by name in the target workspace. Links inside the page to work items of the old workspace stay as they are and are named as a warning in the preview |
| Cycle, module, parent outside the moved tree, intake record, estimate without a matching value | —                                              | Dropped and listed                                                                                                                                                                                                                                                                                                                                                                 |

## 5. Affected surface

- **API:** new endpoints above; no change to existing response shapes.
- **Data model:** one new table `moved_entities` (migration + lockfile).
- **Web:** `MoveToModal` (workspace + project picker, preview), menu entries for work items and pages,
  redirect lookup when the work item / page detail returns 404/403.
- **i18n:** new keys under `move` in `en` and every locale (sync check).

## 6. Risks

| Risk                                                                                                                   | Impact                                    | Mitigation                                                                                                                                               |
| ---------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A model referencing Issue/Page is missed and keeps the old project                                                     | Data visible in the wrong project / leaks | Completeness test over `_meta.related_objects`                                                                                                           |
| Concurrent issue creation in target collides on sequence                                                               | Duplicate keys                            | Same `pg_advisory_xact_lock(project)` the Issue model uses                                                                                               |
| Redirect leaks where an item went                                                                                      | Info disclosure                           | Resolve only when the caller can view the item now; otherwise 404                                                                                        |
| Cross-workspace page move leaves workspace-scoped rows (labels, versions, logs, comments, assets) in the old workspace | Broken UI / leak into the old workspace   | Every reference to Page is in the handler table, the completeness test covers it, contract test asserts nothing of the tree is left in the old workspace |
| Background tasks (webhooks, notifications) see half a move                                                             | Inconsistent events                       | Only enqueue after commit (`transaction.on_commit`)                                                                                                      |

## 7. Rollout & validation

- Two stacked branches: `feat/move-across-projects` (work items and pages, same workspace) →
  `feat/move-pages-across-workspaces` (pages only, to a project in another workspace).
- Validation: contract tests per rule in §2, rollback test (forced failure mid-apply), completeness test.
- Rollback: revert the branches; the migration only adds a table.

## 8. Work breakdown

1. `MovedEntity` model + migration.
2. Issue move service (plan/apply) + endpoints + tests.
3. Page move service + endpoints + tests.
4. Move targets + resolve endpoints + tests.
5. Web: service, modal, menu entries, redirect on 404, i18n.
6. Branch 2 (pages only): lift the same-workspace check for pages, re-point workspace-scoped page rows,
   map workspace labels, warn about links to old-workspace work items; page picker lists other
   workspaces; tests. Work items keep refusing other workspaces.
