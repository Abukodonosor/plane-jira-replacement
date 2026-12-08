# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Manual order of the pages in a project's page tree.

Siblings (pages of one project under the same parent) are ordered by
(sort_order, created_at, id). Migration 0126 numbered the pages that existed before manual
ordering in the order the list showed them (last modified first), and new pages are placed
first among their siblings; the tie-break only matters for pages that still share a value. A move places the page at the
midpoint between its new neighbours; when there is no usable gap (ties, or floats worn
thin) the group is renumbered first, in its current order, so nobody's relative position
changes.

The order is computed over all siblings, including private pages the requester cannot see,
so that everyone shares one order; nothing about those pages is returned.
"""

# Django imports
from django.db import transaction

# Module imports
from plane.db.models import Page

SORT_ORDER_STEP = 1000.0
# below this, midpoints stop being reliably distinct floats
MIN_SORT_ORDER_GAP = 1e-6
SIBLING_ORDERING = ("sort_order", "created_at", "id")


def _siblings(project_id, parent_id, exclude_id=None, lock=False):
    queryset = Page.objects.filter(
        project_pages__project_id=project_id,
        project_pages__deleted_at__isnull=True,
        parent_id=parent_id,
    )
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    if lock:
        # lock only the page rows; concurrent moves in one group would otherwise interleave
        queryset = queryset.select_for_update(of=("self",))
    return list(queryset.order_by(*SIBLING_ORDERING).only("id", "sort_order", "created_at"))


def _renumber(siblings):
    for index, sibling in enumerate(siblings):
        sibling.sort_order = (index + 1) * SORT_ORDER_STEP
    # bulk_update writes sort_order only, so updated_at (and "last edited") is untouched
    Page.objects.bulk_update(siblings, ["sort_order"])


def _between(previous, following):
    if previous is None and following is None:
        return Page.DEFAULT_SORT_ORDER
    if previous is None:
        return following.sort_order - SORT_ORDER_STEP
    if following is None:
        return previous.sort_order + SORT_ORDER_STEP
    return (previous.sort_order + following.sort_order) / 2


def sort_order_after(project_id, parent_id, page_id, after_id):
    """
    The sort_order that puts page_id right after after_id among the children of parent_id
    (first when after_id is None), and whether the group had to be renumbered for it. Must
    run inside a transaction; it locks the group.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("sort_order_after must run inside a transaction")
    siblings = _siblings(project_id, parent_id, exclude_id=page_id, lock=True)
    index = next((i for i, s in enumerate(siblings) if s.id == after_id), None) if after_id else -1
    if index is None:
        raise ValueError("after_id is not a sibling")

    previous = siblings[index] if index >= 0 else None
    following = siblings[index + 1] if index + 1 < len(siblings) else None
    renumbered = False
    if previous is not None and following is not None:
        if following.sort_order - previous.sort_order < MIN_SORT_ORDER_GAP:
            _renumber(siblings)
            renumbered = True
    return _between(previous, following), renumbered


def sort_order_at_start(project_id, parent_id, exclude_id=None):
    """
    The sort_order that puts a page before all current children of parent_id: new pages show
    first, as they did when the list was ordered by last modified.
    """
    siblings = _siblings(project_id, parent_id, exclude_id=exclude_id)
    return siblings[0].sort_order - SORT_ORDER_STEP if siblings else Page.DEFAULT_SORT_ORDER
