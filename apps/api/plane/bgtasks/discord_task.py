# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Deliver Plane events to Discord.

Two kinds of target share this path:
  - `DiscordWebhook` rows from Workspace settings → Discord notifications (per-project and
    per-event filters, URL encrypted at rest);
  - workspace webhooks (Settings → Webhooks) whose URL is a Discord webhook URL; Discord cannot
    read Plane's JSON payload, so they get the same formatted message.

Work item events come from `issue_activity` (one call per save, already split into field
changes with old and new values), not from the per-field webhook events, so a save that changes
several fields is one message. Page events are queued by the page views.

Task arguments carry ids and short values only, never the URL: Celery logs and result backends
keep arguments, and the URL is a credential.
"""

import json
import logging
import math
import random
import uuid

from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from plane.bgtasks.discord.changes import change_from_row
from plane.bgtasks.discord.kinds import (
    ATTACHMENT_CREATED,
    ATTACHMENT_DELETED,
    COMMENT_CREATED,
    COMMENT_KINDS,
    COMMENT_UPDATED,
    DESCRIPTION_UPDATED,
    MOVE_KINDS,
    PAGE_CREATED,
    PAGE_DELETED,
    PAGE_KINDS,
    PAGE_UPDATED,
    WORK_ITEM_ACTIVITY,
    WORK_ITEM_CREATED,
    WORK_ITEM_DELETED,
    subscription_flag,
)
from plane.bgtasks.discord.message import build_message, event_project_ids, test_message
from plane.bgtasks.discord.sender import DeliveryResult, post_message
from plane.db.models import DiscordWebhook, Page, Webhook
from plane.license.utils.encryption import decrypt_data
from plane.settings.redis import redis_instance
from plane.utils.discord_webhook import discord_webhook_fingerprint, is_discord_webhook_url
from plane.utils.exception_logger import log_exception
from plane.utils.uuid import is_valid_uuid

logger = logging.getLogger("plane.worker")

TARGET_DISCORD_WEBHOOK = "discord_webhook"
TARGET_WEBHOOK = "webhook"
# Retries for failures (5xx, network). Waiting for Discord's rate limit is not a failure: a
# burst (a bulk edit) can keep messages waiting for a while, so waits get a larger budget.
MAX_RETRIES = 5
MAX_RATE_LIMIT_WAITS = 30
MAX_COUNTDOWN = 300
# Spread messages that wait for the same bucket, so they do not all come back at once.
RATE_LIMIT_JITTER = 4.0

# Quiet time before a debounced event is sent. The editors autosave every few seconds: the
# message goes out once the author has stopped for this long.
DESCRIPTION_DEBOUNCE = 120
PAGE_UPDATE_DEBOUNCE = 120
# A new page is announced once it has had a title for this long, so the name that is posted is
# the one the author finished typing, not its first letter.
PAGE_CREATED_DEBOUNCE = 60
PAGE_ANNOUNCED_TTL = 60 * 60 * 24 * 180


# --------------------------------------------------------------------------------- dispatching


def _targets(kind, event_id, activity, slug):
    """(target type, target id, activity for that target) for everyone who wants this event."""
    project_ids = event_project_ids(kind, event_id)
    if kind in MOVE_KINDS and is_valid_uuid(str(activity.get("from_project_id"))):
        # The team the item left hears about it too. For a page that left the workspace, the
        # caller dispatches once per workspace; the slug filter below keeps them apart.
        project_ids = [*project_ids, activity["from_project_id"]]
    if not project_ids:
        return []
    if kind == WORK_ITEM_ACTIVITY:
        kinds = list(dict.fromkeys(c["kind"] for c in activity.get("changes") or []))
    else:
        kinds = [kind]
    if not kinds:
        return []

    wants = Q()
    for k in kinds:
        wants |= Q(**{subscription_flag(k): True})
    hooks = (
        DiscordWebhook.objects.filter(workspace__slug=slug, is_active=True)
        .filter(wants)
        .filter(Q(all_projects=True) | Q(projects__id__in=project_ids, projects__deleted_at__isnull=True))
        .distinct()
    )
    targets = []
    for hook in hooks:
        hook_activity = activity
        if kind == WORK_ITEM_ACTIVITY:
            # Only the changes this target follows (a channel for status changes only, say).
            changes = [c for c in activity["changes"] if getattr(hook, subscription_flag(c["kind"]), False)]
            hook_activity = {**activity, "changes": changes}
        targets.append((TARGET_DISCORD_WEBHOOK, str(hook.id), hook_activity))

    # Workspace webhooks with a Discord URL follow their own work item / comment switches; pages
    # are not webhook events.
    if kind not in PAGE_KINDS:
        switch = "issue_comment" if kind in COMMENT_KINDS else "issue"
        for webhook in Webhook.objects.filter(workspace__slug=slug, is_active=True, **{switch: True}):
            if is_discord_webhook_url(webhook.url):
                targets.append((TARGET_WEBHOOK, str(webhook.id), activity))
    return targets


def dispatch_event(kind, event_id, activity, slug, current_site):
    """Queue one delivery per Discord target interested in this event."""
    for target, target_id, target_activity in _targets(kind, event_id, activity, slug):
        discord_notify_task.delay(target, target_id, kind, str(event_id), target_activity, current_site)


def _json(value):
    if isinstance(value, dict):
        return value
    try:
        loaded = json.loads(value) if value else {}
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def issue_activity_events(activity_type, rows, requested_data, current_instance, issue_id, actor_id):
    """What one `issue_activity` call announces: [(kind, event id, activity, debounce key)].

    `rows` are the `IssueActivity` rows the call recorded. Relations are recorded on both work
    items; only the side the user acted on is announced."""
    actor = str(actor_id) if actor_id else None
    base = {"actor_id": actor}
    requested, current = _json(requested_data), _json(current_instance)
    issue_id = str(issue_id) if issue_id else None
    events = []

    if activity_type == "issue.activity.created" and issue_id:
        return [(WORK_ITEM_CREATED, issue_id, base, None)]
    if activity_type == "issue.activity.deleted" and issue_id:
        return [(WORK_ITEM_DELETED, issue_id, {**base, "verb": "deleted"}, None)]
    if activity_type.startswith("comment.activity."):
        verb = activity_type.rsplit(".", 1)[-1]
        if verb == "deleted":
            comment_id = requested.get("comment_id")
        else:
            comment_id = next((str(r.issue_comment_id) for r in rows if r.issue_comment_id), None)
        if not is_valid_uuid(str(comment_id)):
            return []
        kind = COMMENT_CREATED if verb == "created" else COMMENT_UPDATED
        return [(kind, str(comment_id), {**base, "verb": verb}, None)]
    if activity_type == "attachment.activity.created":
        asset_id = current.get("id")
        return [(ATTACHMENT_CREATED, str(asset_id), base, None)] if is_valid_uuid(str(asset_id)) else []
    if activity_type == "attachment.activity.deleted":
        asset_id = current.get("id")
        event_id = str(asset_id) if is_valid_uuid(str(asset_id)) else issue_id
        return [(ATTACHMENT_DELETED, event_id, base, None)] if event_id else []

    changes = []
    for row in rows:
        change = change_from_row(row)
        if not change:
            continue
        is_relation = activity_type.startswith("issue_relation.")
        if is_relation and issue_id and change["issue_id"] != issue_id:
            continue
        changes.append(change)
    if changes:
        events.append((WORK_ITEM_ACTIVITY, changes[0]["issue_id"], {**base, "changes": changes}, None))

    if (
        activity_type == "issue.activity.updated"
        and issue_id
        and "description_html" in requested
        and requested.get("description_html") != current.get("description_html")
    ):
        events.append((DESCRIPTION_UPDATED, issue_id, base, f"description:{issue_id}:{actor}"))
    return events


def dispatch_issue_activity(activity_type, rows, requested_data, current_instance, issue_id, actor_id, slug, origin):
    """Called by `issue_activity` once the save's activity rows are stored. Never raises: the
    activity feed must not fail because of Discord."""
    try:
        for kind, event_id, activity, debounce_key in issue_activity_events(
            activity_type, rows, requested_data, current_instance, issue_id, actor_id
        ):
            if debounce_key:
                debounce_event(debounce_key, DESCRIPTION_DEBOUNCE, kind, event_id, activity, slug, origin)
            else:
                dispatch_event(kind, event_id, activity, slug, origin)
    except Exception as exc:
        log_exception(exc)


@shared_task
def discord_work_items_deleted_task(issue_ids, actor_id, slug, current_site=None):
    """Bulk delete records no activity, so its views queue this: one message per work item."""
    activity = {"actor_id": str(actor_id) if actor_id else None, "verb": "deleted"}
    for issue_id in issue_ids:
        try:
            dispatch_event(WORK_ITEM_DELETED, str(issue_id), activity, slug, current_site)
        except Exception as exc:
            log_exception(exc)


def queue_work_items_deleted(issue_ids, actor_id, slug, current_site=None):
    from django.db import transaction

    ids = [str(i) for i in issue_ids]
    if ids:
        transaction.on_commit(
            lambda: discord_work_items_deleted_task.delay(ids, str(actor_id) if actor_id else None, slug, current_site)
        )


@shared_task
def discord_moved_event_task(kind, event_id, activity, slug, current_site=None):
    """A work item or page moved to another project. Moves don't go through the activity
    pipeline (they rewrite rows in place), so the move views queue this."""
    try:
        dispatch_event(kind, str(event_id), activity, slug, current_site)
    except Exception as exc:
        log_exception(exc)


def queue_moved_event(kind, event_id, activity, slug, current_site=None):
    """Queue a move announcement once the move has committed. `activity` holds ids and short
    values only: the actor, the project it came from, the old and new key, the count of
    sub-items or child pages that went along."""
    from django.db import transaction

    transaction.on_commit(lambda: discord_moved_event_task.delay(kind, str(event_id), activity, slug, current_site))


# ---------------------------------------------------------------------------------- debounce


def _debounce_key(key):
    return f"discord:debounce:{key}"


def _decode(value):
    return value.decode() if isinstance(value, bytes) else value


def debounce_event(key, delay, kind, event_id, activity, slug, current_site):
    """Send the event once nothing has re-armed `key` for `delay` seconds (trailing debounce).
    Every call replaces the token; only the task holding the latest token sends."""
    token = uuid.uuid4().hex
    redis_instance().set(_debounce_key(key), token, ex=delay + 3600)
    discord_debounced_event_task.apply_async(
        args=(key, token, kind, str(event_id), activity, slug, current_site), countdown=delay
    )


def _page_announced_key(page_id):
    return f"discord:page-announced:{page_id}"


@shared_task
def discord_debounced_event_task(key, token, kind, event_id, activity, slug, current_site=None):
    try:
        ri = redis_instance()
        if _decode(ri.get(_debounce_key(key))) != token:
            return  # re-armed since: a later task sends
        ri.delete(_debounce_key(key))
        # A page is announced as new once, however often it is renamed or made public again.
        if kind == PAGE_CREATED and not ri.set(_page_announced_key(event_id), "1", nx=True, ex=PAGE_ANNOUNCED_TTL):
            return
        if kind == PAGE_UPDATED:
            renamed_key = _page_renamed_key(event_id, activity.get("actor_id"))
            old_name = _decode(ri.get(renamed_key))
            if old_name is not None:
                ri.delete(renamed_key)
                activity = {**activity, "old_name": old_name}
        dispatch_event(kind, event_id, activity, slug, current_site)
    except Exception as exc:
        log_exception(exc)


# ------------------------------------------------------------------------------------- pages


@shared_task
def discord_page_event_task(kind, event_id, actor_id, slug, current_site=None, verb=None):
    """Page events do not go through Plane's webhook pipeline (it has no page events), so the
    page views queue this directly. Only Discord notification targets receive them."""
    if kind not in PAGE_KINDS:
        return
    activity = {"actor_id": str(actor_id) if actor_id else None}
    if verb:
        activity["verb"] = verb
    try:
        if kind == PAGE_DELETED and verb in ("archived", "deleted"):
            # Gone before its "new page" message went out: the channel never heard of it, so
            # it hears nothing now either (and the pending announcement is dropped).
            ri = redis_instance()
            if ri.exists(_debounce_key(f"page-created:{event_id}")):
                ri.delete(_debounce_key(f"page-created:{event_id}"))
                return
        dispatch_event(kind, event_id, activity, slug, current_site)
    except Exception as exc:
        log_exception(exc)


def queue_page_event(kind, event_id, actor_id, slug, current_site=None, verb=None):
    """Call from a page view: queues the event once the surrounding transaction commits, so the
    worker sees the saved page or comment."""
    from django.db import transaction

    transaction.on_commit(
        lambda: discord_page_event_task.delay(
            kind, str(event_id), str(actor_id) if actor_id else None, slug, current_site, verb
        )
    )


def _page_renamed_key(page_id, actor_id):
    return f"discord:page-renamed:{page_id}:{actor_id}"


def _page_saved(page_id, actor_id, slug, current_site, was_visible, changed, old_name=None):
    page = Page.objects.filter(pk=page_id).values("access", "name", "archived_at").first()
    if not page or page["access"] != Page.PUBLIC_ACCESS or page["archived_at"] or not (page["name"] or "").strip():
        return  # private, archived or Untitled: nothing to say
    activity = {"actor_id": str(actor_id) if actor_id else None}
    ri = redis_instance()
    creation_pending = ri.exists(_debounce_key(f"page-created:{page_id}"))
    if creation_pending or (not was_visible and not ri.exists(_page_announced_key(page_id))):
        # Newly named or newly public: announce it as new, after the title settles. Edits
        # meanwhile only push the announcement back; it shows the content as it is then.
        debounce_event(
            f"page-created:{page_id}", PAGE_CREATED_DEBOUNCE, PAGE_CREATED, page_id, activity, slug, current_site
        )
        return
    if changed:
        if old_name is not None:
            # The title before this burst of edits: kept until the update message goes out.
            ri.set(_page_renamed_key(page_id, actor_id), old_name, nx=True, ex=PAGE_UPDATE_DEBOUNCE + 3600)
        debounce_event(
            f"page-updated:{page_id}:{actor_id}",
            PAGE_UPDATE_DEBOUNCE,
            PAGE_UPDATED,
            page_id,
            activity,
            slug,
            current_site,
        )


def queue_page_saved(page_id, actor_id, slug, current_site=None, *, was_visible=True, changed=True, old_name=None):
    """Call from a page view after a page was created or saved. `was_visible`: the page had a
    title and was public before this save (False for a new page). Untitled and private pages are
    never announced; a page is announced as new when it first has both."""
    from django.db import transaction

    def run():
        try:
            _page_saved(str(page_id), actor_id, slug, current_site, was_visible, changed, old_name)
        except Exception as exc:
            log_exception(exc)

    transaction.on_commit(run)


# ---------------------------------------------------------------------------------- delivery


def _load_target(target, target_id):
    """(object, url) for an active target, or (None, None)."""
    if target == TARGET_DISCORD_WEBHOOK:
        hook = DiscordWebhook.objects.filter(pk=target_id, is_active=True).first()
        return (hook, decrypt_data(hook.url_encrypted)) if hook else (None, None)
    if target == TARGET_WEBHOOK:
        hook = Webhook.objects.filter(pk=target_id, is_active=True).first()
        return (hook, hook.url) if hook and is_discord_webhook_url(hook.url) else (None, None)
    return None, None


def _bucket_key(url):
    # Keyed by the URL's digest, so two settings pointing at one Discord webhook share a bucket.
    return f"discord:ratelimit:{discord_webhook_fingerprint(url)[:32]}"


def record_delivery(target, hook, result, kind, payload, retry_count=0):
    """Remember the outcome where admins look for it. Never stores the URL."""
    if target == TARGET_DISCORD_WEBHOOK:
        DiscordWebhook.objects.filter(pk=hook.pk).update(
            last_delivery_at=timezone.now(),
            last_delivery_status=(
                DiscordWebhook.DeliveryStatus.SUCCESS if result.ok else DiscordWebhook.DeliveryStatus.FAILED
            ),
            last_delivery_error="" if result.ok else result.error,
        )
        return
    from plane.bgtasks.webhook_task import save_webhook_log

    save_webhook_log(
        webhook=hook,
        request_method="POST",
        request_headers=json.dumps({"Content-Type": "application/json", "X-Plane-Format": "discord"}),
        request_body=json.dumps(payload),
        response_status=str(result.status_code or ""),
        response_headers="",
        response_body=result.response_body if result.ok else result.error,
        retry_count=retry_count,
        event_type=kind,
    )


def _wait(seconds):
    return min(MAX_COUNTDOWN, math.ceil(seconds + random.uniform(0, RATE_LIMIT_JITTER)))


@shared_task(bind=True, max_retries=MAX_RETRIES)
def discord_notify_task(self, target, target_id, kind, event_id, activity, current_site=None):
    try:
        hook, url = _load_target(target, target_id)
        if not hook:
            return
        if not url:
            record_delivery(
                target,
                hook,
                DeliveryResult(ok=False, error="The stored webhook URL could not be read. Enter it again."),
                kind,
                {},
            )
            return

        # Respect a bucket another delivery found empty, instead of earning a 429.
        ri = redis_instance()
        key = _bucket_key(url)
        wait_ms = ri.pttl(key)
        if wait_ms and wait_ms > 0 and self.request.retries < MAX_RATE_LIMIT_WAITS:
            raise self.retry(countdown=_wait(wait_ms / 1000 + 1), max_retries=MAX_RATE_LIMIT_WAITS)

        message = build_message(kind, event_id, activity, current_site)
        if message is None:
            return
        result = post_message(url, message.payload, message.files)

        if result.bucket_reset_after:
            ri.set(key, "1", px=max(1, int(result.bucket_reset_after * 1000)))

        if not result.ok and result.retry_after is not None:
            rate_limited = result.status_code == 429
            budget = MAX_RATE_LIMIT_WAITS if rate_limited else MAX_RETRIES
            if self.request.retries < budget:
                logger.warning(
                    "Discord delivery will be retried",
                    extra={
                        "target": target,
                        "target_id": target_id,
                        "status": result.status_code,
                        "error": result.error,
                    },
                )
                countdown = (
                    _wait(result.retry_after)
                    if rate_limited
                    else min(MAX_COUNTDOWN, math.ceil(result.retry_after) + self.request.retries * 5)
                )
                raise self.retry(countdown=countdown, max_retries=budget)

        record_delivery(target, hook, result, kind, message.payload, self.request.retries)
        if not result.ok:
            logger.warning(
                "Discord delivery failed",
                extra={"target": target, "target_id": target_id, "status": result.status_code, "error": result.error},
            )
    except self.MaxRetriesExceededError:
        return
    except Exception as exc:
        from celery.exceptions import Retry

        if isinstance(exc, Retry):
            raise
        log_exception(exc)


def send_test_message(discord_webhook):
    """Send the test card now (admin action) and record the outcome."""
    url = decrypt_data(discord_webhook.url_encrypted)
    if not url:
        result = DeliveryResult(ok=False, error="The stored webhook URL could not be read. Enter it again.")
        record_delivery(TARGET_DISCORD_WEBHOOK, discord_webhook, result, "test", {})
        return result
    message = test_message(discord_webhook.workspace, getattr(settings, "WEB_URL", None))
    result = post_message(url, message.payload)
    if result.bucket_reset_after:
        try:
            redis_instance().set(_bucket_key(url), "1", px=max(1, int(result.bucket_reset_after * 1000)))
        except Exception:
            pass
    record_delivery(TARGET_DISCORD_WEBHOOK, discord_webhook, result, "test", message.payload)
    return result
