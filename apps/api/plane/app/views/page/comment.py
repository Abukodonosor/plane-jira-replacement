# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import uuid

# Django imports
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone

# Third party imports
from bs4 import BeautifulSoup

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.app.permissions import ROLE
from plane.app.serializers import UserLiteSerializer
from plane.app.serializers.page_comment import (
    PageCommentCreateSerializer,
    PageCommentEditSerializer,
    PageCommentSerializer,
    PageCommentUpdateSerializer,
)
from plane.bgtasks.discord.message import PAGE_COMMENT_CREATED, PAGE_COMMENT_RESOLVED
from plane.bgtasks.discord_task import queue_page_event
from plane.db.models import (
    Page,
    PageComment,
    PageCommentEdit,
    PageCommentMention,
    PageCommentThreadEvent,
    Project,
    ProjectMember,
    User,
)
from plane.utils.host import base_host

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

    People @mentioned in a thread may also resolve and reopen it (guests included), but only
    if they can read the page in the first place: a mention never grants access.
    """

    def __init__(self, user, slug, project_id, page_id):
        self.user = user
        self.page = None
        self.project = None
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
        self.project = project
        self.is_frozen = page.archived_at is not None or page.is_locked
        self.can_write = not self.is_frozen and role in (ROLE.ADMIN.value, ROLE.MEMBER.value)

    @property
    def can_read(self):
        return self.page is not None

    def can_resolve(self, thread):
        """Writers, and anyone mentioned in the thread, may resolve or reopen it."""
        if self.can_write:
            return True
        if not self.can_read or self.is_frozen:
            return False
        return PageCommentMention.objects.filter(
            Q(comment_id=thread.id) | Q(comment__parent_id=thread.id),
            mentioned_user=self.user,
        ).exists()

    def reader_memberships(self):
        """Active project memberships of everyone who can read this page, by the rules above."""
        memberships = ProjectMember.objects.filter(project=self.project, is_active=True, member__is_active=True)
        if self.page.access == Page.PRIVATE_ACCESS:
            return memberships.filter(member_id=self.page.owned_by_id)
        if not self.project.guest_view_all_features:
            memberships = memberships.filter(~Q(role=ROLE.GUEST.value) | Q(member_id=self.page.owned_by_id))
        return memberships


MENTION_ATTRIBUTE = "data-mention-user-id"
MAX_MENTIONS_PER_COMMENT = 50


def _mentioned_user_ids(comment_html):
    """The user ids mentioned in a comment, from its mention spans; None if one is malformed."""
    ids = []
    for tag in BeautifulSoup(comment_html or "", "html.parser").find_all(attrs={MENTION_ATTRIBUTE: True}):
        try:
            ids.append(uuid.UUID(str(tag.get(MENTION_ATTRIBUTE))))
        except ValueError:
            return None
    return list(dict.fromkeys(ids))


def _validate_mentions(access, comment_html):
    """(mentioned ids, error response). Only people who can read the page can be mentioned."""
    ids = _mentioned_user_ids(comment_html)
    if ids is None:
        return None, Response({"error": "Invalid mention"}, status=status.HTTP_400_BAD_REQUEST)
    if len(ids) > MAX_MENTIONS_PER_COMMENT:
        return None, Response({"error": "Too many mentions"}, status=status.HTTP_400_BAD_REQUEST)
    readers = set(access.reader_memberships().filter(member_id__in=ids).values_list("member_id", flat=True))
    if set(ids) - readers:
        return None, Response(
            {"error": "Only people who can see this page can be mentioned"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return ids, None


def _sync_mentions(comment, mentioned_ids, user):
    """Make the stored mentions match the comment's current text."""
    PageCommentMention.all_objects.filter(comment=comment).exclude(mentioned_user_id__in=mentioned_ids).delete()
    existing = set(PageCommentMention.objects.filter(comment=comment).values_list("mentioned_user_id", flat=True))
    PageCommentMention.objects.bulk_create(
        [
            PageCommentMention(
                comment=comment,
                mentioned_user_id=mentioned_id,
                project_id=comment.project_id,
                workspace_id=comment.workspace_id,
                created_by=user,
                updated_by=user,
            )
            for mentioned_id in mentioned_ids
            if mentioned_id not in existing
        ]
    )


def _read_only_response(access):
    reason = "archived" if access.page.archived_at else "locked" if access.page.is_locked else None
    message = f"Comments are read-only on a {reason} page" if reason else "You cannot comment on this page"
    return Response({"error": message}, status=status.HTTP_403_FORBIDDEN)


def _comments_of(page):
    return (
        PageComment.objects.filter(page=page)
        .annotate(edit_count=Count("edits", filter=Q(edits__deleted_at__isnull=True), distinct=True))
        .prefetch_related(
            Prefetch("mentions", queryset=PageCommentMention.objects.only("comment_id", "mentioned_user_id"))
        )
    )


def _serialize(comment):
    data = PageCommentSerializer(comment).data
    data["mention_ids"] = [str(mention.mentioned_user_id) for mention in comment.mentions.all()]
    if comment.removed_at is not None:
        # a removed thread starter keeps its place for the replies, not its content
        data.update({"comment_html": "", "comment_json": {}, "actor": None, "edit_count": 0, "mention_ids": []})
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
        mentioned_ids, mention_error = _validate_mentions(access, data["comment_html"])
        if mention_error:
            return mention_error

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
                _sync_mentions(comment, mentioned_ids, request.user)
        except IntegrityError:
            return Response(
                {"error": "This text already has a comment thread"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queue_page_event(
            PAGE_COMMENT_CREATED, comment.pk, request.user.id, slug, base_host(request=request, is_app=True)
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
        mentioned_ids, mention_error = _validate_mentions(access, new_html)
        if mention_error:
            return mention_error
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
                _sync_mentions(comment, mentioned_ids, request.user)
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
            PageCommentMention.all_objects.filter(comment=comment).delete()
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
        if comment.parent_id is not None:
            return None, Response({"error": "Only a thread can be resolved"}, status=status.HTTP_400_BAD_REQUEST)
        if not access.can_resolve(comment):
            return None, _read_only_response(access)
        return comment, None

    def _record(self, comment, event, user):
        PageCommentThreadEvent.objects.create(
            thread=comment,
            event=event,
            actor=user,
            project_id=comment.project_id,
            created_by=user,
            updated_by=user,
        )

    def post(self, request, slug, project_id, page_id, comment_id):
        comment, error = self._thread(request, slug, project_id, page_id, comment_id)
        if error:
            return error
        if comment.resolved_at is None:
            with transaction.atomic():
                comment.resolved_at = timezone.now()
                comment.resolved_by = request.user
                comment.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
                self._record(comment, PageCommentThreadEvent.RESOLVED, request.user)
                queue_page_event(
                    PAGE_COMMENT_RESOLVED, comment.pk, request.user.id, slug, base_host(request=request, is_app=True)
                )
        return Response(_serialize(_comments_of(comment.page).get(pk=comment.pk)), status=status.HTTP_200_OK)

    def delete(self, request, slug, project_id, page_id, comment_id):
        comment, error = self._thread(request, slug, project_id, page_id, comment_id)
        if error:
            return error
        if comment.resolved_at is not None:
            with transaction.atomic():
                comment.resolved_at = None
                comment.resolved_by = None
                comment.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
                self._record(comment, PageCommentThreadEvent.REOPENED, request.user)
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


class PageCommentThreadActivityEndpoint(BaseAPIView):
    """
    Everything that happened in one thread, oldest first: its start, replies, each edit with
    the text it replaced, removal of the starter, and every resolve and reopen with who and
    when. Same read rule as the comments themselves; deleted replies are gone from it too.
    """

    def get(self, request, slug, project_id, page_id, comment_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return _page_not_found()
        thread = PageComment.objects.filter(pk=comment_id, page=access.page, parent__isnull=True).first()
        if thread is None:
            return Response({"error": "Thread not found"}, status=status.HTTP_404_NOT_FOUND)

        comments = list(PageComment.objects.filter(Q(pk=thread.pk) | Q(parent_id=thread.pk)))
        activity = []
        for comment in comments:
            is_starter = comment.pk == thread.pk
            activity.append(
                {
                    "type": "created" if is_starter else "replied",
                    "comment_id": str(comment.pk),
                    # a removed starter does not reveal its author
                    "actor": None if comment.removed_at else str(comment.actor_id),
                    "at": comment.created_at,
                }
            )
            if comment.removed_at:
                activity.append(
                    {"type": "removed", "comment_id": str(comment.pk), "actor": None, "at": comment.removed_at}
                )
        for edit in PageCommentEdit.objects.filter(comment__in=comments):
            activity.append(
                {
                    "type": "edited",
                    "comment_id": str(edit.comment_id),
                    "actor": str(edit.created_by_id) if edit.created_by_id else None,
                    "at": edit.created_at,
                    "previous_html": edit.comment_html,
                }
            )
        for event in PageCommentThreadEvent.objects.filter(thread=thread):
            activity.append(
                {
                    "type": event.event,
                    "comment_id": str(thread.pk),
                    "actor": str(event.actor_id) if event.actor_id else None,
                    "at": event.created_at,
                }
            )
        activity.sort(key=lambda item: item["at"])
        return Response(activity, status=status.HTTP_200_OK)


class PageCommentMentionableEndpoint(BaseAPIView):
    """
    The people the @mention picker offers: the workspace's active members, each marked with
    whether they can see this page. Only those who can are taggable (the server enforces it on
    save); the others are listed so the picker can show why they are not.
    """

    def get(self, request, slug, project_id, page_id):
        access = PageCommentAccess(request.user, slug, project_id, page_id)
        if not access.can_read:
            return _page_not_found()
        reader_ids = set(access.reader_memberships().values_list("member_id", flat=True))
        users = (
            User.objects.filter(
                member_workspace__workspace=access.page.workspace,
                member_workspace__is_active=True,
                member_workspace__deleted_at__isnull=True,
                is_active=True,
                is_bot=False,
            )
            .order_by("display_name")
            .distinct()
        )
        return Response(
            [{**UserLiteSerializer(user).data, "can_access": user.id in reader_ids} for user in users],
            status=status.HTTP_200_OK,
        )
