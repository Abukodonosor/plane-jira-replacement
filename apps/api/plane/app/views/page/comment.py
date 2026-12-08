# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE
from plane.app.serializers.page_comment import (
    PageCommentCreateSerializer,
    PageCommentEditSerializer,
    PageCommentSerializer,
    PageCommentUpdateSerializer,
)
from plane.db.models import Page, PageComment, PageCommentEdit, Project, ProjectMember

from ..base import BaseAPIView


def _page_not_found():
    # the same answer for a missing page and one the user may not see, so neither leaks
    return Response({"error": "Page not found"}, status=status.HTTP_404_NOT_FOUND)


class PageCommentAccess:
    """
    What the requesting user may do with the comments of one page.

    Reading follows who can see the page: an active member of the URL's project, the page
    actively linked to that project, private pages only for their owner, and guests only on
    pages they own unless the project lets guests view everything.

    Writing (comment, reply, edit, resolve) also needs a page that is neither archived nor
    locked and an admin or member role: the same people who can change the page itself,
    which inline comments need anyway since they add a mark to the document.
    """

    def __init__(self, user, slug, project_id, page_id):
        self.page = None
        self.can_write = False

        project = Project.objects.filter(pk=project_id, workspace__slug=slug, archived_at__isnull=True).first()
        if project is None:
            return
        role = (
            ProjectMember.objects.filter(member=user, project=project, is_active=True)
            .values_list("role", flat=True)
            .first()
        )
        if not role:
            return
        page = Page.objects.filter(
            pk=page_id,
            workspace__slug=slug,
            project_pages__project_id=project_id,
            project_pages__deleted_at__isnull=True,
        ).first()
        if page is None:
            return

        is_owner = page.owned_by_id == user.id
        if page.access == Page.PRIVATE_ACCESS and not is_owner:
            return
        if role == ROLE.GUEST.value and not is_owner and not project.guest_view_all_features:
            return

        self.page = page
        self.can_write = (
            page.archived_at is None and not page.is_locked and role in (ROLE.ADMIN.value, ROLE.MEMBER.value)
        )

    @property
    def can_read(self):
        return self.page is not None


def _read_only_response(access):
    reason = "archived" if access.page.archived_at else "locked" if access.page.is_locked else None
    message = f"Comments are read-only on a {reason} page" if reason else "You cannot comment on this page"
    return Response({"error": message}, status=status.HTTP_403_FORBIDDEN)


def _comments_of(page):
    return PageComment.objects.filter(page=page).annotate(
        edit_count=Count("edits", filter=Q(edits__deleted_at__isnull=True))
    )


def _serialize(comment):
    data = PageCommentSerializer(comment).data
    if comment.removed_at is not None:
        # a removed thread starter keeps its place for the replies, not its content
        data.update({"comment_html": "", "comment_json": {}, "actor": None, "edit_count": 0})
    return data


class PageCommentEndpoint(BaseAPIView):
    def get(self, request, slug, project_id, page_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return _page_not_found()
        comments = _comments_of(access.page).order_by("created_at")
        return Response([_serialize(comment) for comment in comments], status=status.HTTP_200_OK)

    def post(self, request, slug, project_id, page_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return _page_not_found()
        if not access.can_write:
            return _read_only_response(access)

        serializer = PageCommentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data

        parent = None
        if data["parent"]:
            parent = PageComment.objects.filter(pk=data["parent"], page=access.page).first()
            if parent is None:
                return Response({"error": "Comment not found"}, status=status.HTTP_400_BAD_REQUEST)
            # replies always hang off the thread's first comment
            if parent.parent_id is not None:
                parent = parent.parent

        try:
            with transaction.atomic():
                comment = PageComment.objects.create(
                    page=access.page,
                    project_id=project_id,
                    parent=parent,
                    actor=request.user,
                    comment_html=data["comment_html"],
                    comment_json=data["comment_json"],
                    anchor_id=data["anchor_id"],
                    anchor_text=data["anchor_text"],
                    created_by=request.user,
                    updated_by=request.user,
                )
        except IntegrityError:
            return Response(
                {"error": "This text already has a comment thread"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        comment = _comments_of(access.page).get(pk=comment.pk)
        return Response(_serialize(comment), status=status.HTTP_201_CREATED)


class PageCommentDetailEndpoint(BaseAPIView):
    def _get(self, request, slug, project_id, page_id, comment_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return access, None, _page_not_found()
        comment = PageComment.objects.filter(pk=comment_id, page=access.page).first()
        if comment is None:
            return access, None, Response({"error": "Comment not found"}, status=status.HTTP_404_NOT_FOUND)
        if not access.can_write:
            return access, comment, _read_only_response(access)
        if comment.actor_id != request.user.id or comment.removed_at is not None:
            return (
                access,
                comment,
                Response({"error": "Only the author can change this comment"}, status=status.HTTP_403_FORBIDDEN),
            )
        return access, comment, None

    def patch(self, request, slug, project_id, page_id, comment_id):
        access, comment, error = self._get(request, slug, project_id, page_id, comment_id)
        if error:
            return error
        serializer = PageCommentUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        new_html = serializer.validated_data["comment_html"]
        if new_html != comment.comment_html:
            with transaction.atomic():
                PageCommentEdit.objects.create(
                    comment=comment,
                    project_id=comment.project_id,
                    comment_html=comment.comment_html,
                    comment_json=comment.comment_json,
                    created_by=request.user,
                    updated_by=request.user,
                )
                comment.comment_html = new_html
                comment.comment_json = serializer.validated_data["comment_json"]
                comment.edited_at = timezone.now()
                comment.updated_by = request.user
                comment.save()
        comment = _comments_of(access.page).get(pk=comment.pk)
        return Response(_serialize(comment), status=status.HTTP_200_OK)

    def delete(self, request, slug, project_id, page_id, comment_id):
        access, comment, error = self._get(request, slug, project_id, page_id, comment_id)
        if error:
            return error

        with transaction.atomic():
            # deleting a comment removes its text everywhere: history rows are hard-deleted
            # (all_objects is the plain manager, so this bypasses soft deletion)
            PageCommentEdit.all_objects.filter(comment=comment).delete()
            if comment.parent_id is None and comment.replies.exists():
                comment.comment_html = ""
                comment.comment_json = {}
                comment.removed_at = timezone.now()
                comment.updated_by = request.user
                comment.save()
            else:
                comment.delete()
                # a removed thread starter has no reason to stay once its last reply is gone
                root = comment.parent
                if root is not None and root.removed_at is not None and not root.replies.exists():
                    root.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PageCommentResolveEndpoint(BaseAPIView):
    def _thread(self, request, slug, project_id, page_id, comment_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return None, _page_not_found()
        comment = PageComment.objects.filter(pk=comment_id, page=access.page).first()
        if comment is None:
            return None, Response({"error": "Comment not found"}, status=status.HTTP_404_NOT_FOUND)
        if not access.can_write:
            return None, _read_only_response(access)
        if comment.parent_id is not None:
            return None, Response({"error": "Only a thread can be resolved"}, status=status.HTTP_400_BAD_REQUEST)
        return comment, None

    def post(self, request, slug, project_id, page_id, comment_id):
        comment, error = self._thread(request, slug, project_id, page_id, comment_id)
        if error:
            return error
        if comment.resolved_at is None:
            comment.resolved_at = timezone.now()
            comment.resolved_by = request.user
            comment.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
        return Response(_serialize(_comments_of(comment.page).get(pk=comment.pk)), status=status.HTTP_200_OK)

    def delete(self, request, slug, project_id, page_id, comment_id):
        comment, error = self._thread(request, slug, project_id, page_id, comment_id)
        if error:
            return error
        comment.resolved_at = None
        comment.resolved_by = None
        comment.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
        return Response(_serialize(_comments_of(comment.page).get(pk=comment.pk)), status=status.HTTP_200_OK)


class PageCommentHistoryEndpoint(BaseAPIView):
    def get(self, request, slug, project_id, page_id, comment_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return _page_not_found()
        comment = PageComment.objects.filter(pk=comment_id, page=access.page).first()
        if comment is None:
            return Response({"error": "Comment not found"}, status=status.HTTP_404_NOT_FOUND)
        edits = PageCommentEdit.objects.filter(comment=comment).order_by("created_at")
        return Response(PageCommentEditSerializer(edits, many=True).data, status=status.HTTP_200_OK)
