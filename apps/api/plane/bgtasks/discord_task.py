# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Deliver Plane events to Discord.

Two kinds of target share this path:
  - `DiscordWebhook` rows from Workspace settings → Discord notifications (per-project and
    per-event filters, URL encrypted at rest);
  - workspace webhooks (Settings → Webhooks) whose URL is a Discord webhook URL; Discord cannot
    read Plane's JSON payload, so they get the same formatted message.

Task arguments carry ids only, never the URL: Celery logs and result backends keep arguments,
and the URL is a credential.
"""

import json
import logging
import math

from celery import shared_task
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from plane.bgtasks.discord.message import PAGE_KINDS, build_message, classify_event, event_project_ids, test_message
from plane.bgtasks.discord.sender import DeliveryResult, post_message
from plane.db.models import DiscordWebhook, Webhook
from plane.license.utils.encryption import decrypt_data
from plane.settings.redis import redis_instance
from plane.utils.discord_webhook import discord_webhook_fingerprint, is_discord_webhook_url
from plane.utils.exception_logger import log_exception

logger = logging.getLogger("plane.worker")

TARGET_DISCORD_WEBHOOK = "discord_webhook"
TARGET_WEBHOOK = "webhook"
MAX_RETRIES = 5
MAX_COUNTDOWN = 300


def dispatch_discord_notifications(event, verb, field, old_value, new_value, actor_id, slug, current_site, event_id):
    """Queue one delivery per Discord notification target interested in this event."""
    kind = classify_event(event, verb, field)
    if not kind:
        return
    activity = {"old_value": old_value, "new_value": new_value, "actor_id": str(actor_id) if actor_id else None}
    _dispatch_kind(kind, event_id, activity, slug, current_site)


def _dispatch_kind(kind, event_id, activity, slug, current_site):
    project_ids = event_project_ids(kind, event_id)
    if not project_ids:
        return
    targets = (
        DiscordWebhook.objects.filter(workspace__slug=slug, is_active=True, **{f"on_{kind}": True})
        .filter(Q(all_projects=True) | Q(projects__id__in=project_ids, projects__deleted_at__isnull=True))
        .values_list("id", flat=True)
        .distinct()
    )
    for target_id in targets:
        discord_notify_task.delay(TARGET_DISCORD_WEBHOOK, str(target_id), kind, str(event_id), activity, current_site)


@shared_task
def discord_page_event_task(kind, event_id, actor_id, slug, current_site=None):
    """Page events do not go through Plane's webhook pipeline (it has no page events), so the
    page views queue this directly. Only Discord notification targets receive them."""
    if kind not in PAGE_KINDS:
        return
    try:
        _dispatch_kind(kind, event_id, {"actor_id": str(actor_id) if actor_id else None}, slug, current_site)
    except Exception as exc:
        log_exception(exc)


def queue_page_event(kind, event_id, actor_id, slug, current_site=None):
    """Call from a page view: queues the event once the surrounding transaction commits, so the
    worker sees the saved page or comment."""
    from django.db import transaction

    transaction.on_commit(
        lambda: discord_page_event_task.delay(
            kind, str(event_id), str(actor_id) if actor_id else None, slug, current_site
        )
    )


def queue_webhook_as_discord(webhook, event, verb, field, old_value, new_value, actor_id, current_site, event_id):
    """For a workspace webhook pointing at Discord: queue a formatted message, or nothing for
    events that are not announced (noisy field edits)."""
    kind = classify_event(event, verb, field)
    if not kind:
        return
    activity = {"old_value": old_value, "new_value": new_value, "actor_id": str(actor_id) if actor_id else None}
    discord_notify_task.delay(TARGET_WEBHOOK, str(webhook.id), kind, str(event_id), activity, current_site)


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
        if wait_ms and wait_ms > 0 and self.request.retries < MAX_RETRIES:
            raise self.retry(countdown=min(MAX_COUNTDOWN, math.ceil(wait_ms / 1000) + 1))

        message = build_message(kind, event_id, activity, current_site)
        if message is None:
            return
        result = post_message(url, message.payload, message.files)

        if result.bucket_reset_after:
            ri.set(key, "1", px=max(1, int(result.bucket_reset_after * 1000)))

        if not result.ok and result.retry_after is not None and self.request.retries < MAX_RETRIES:
            logger.warning(
                "Discord delivery will be retried",
                extra={"target": target, "target_id": target_id, "status": result.status_code, "error": result.error},
            )
            raise self.retry(countdown=min(MAX_COUNTDOWN, math.ceil(result.retry_after) + self.request.retries * 5))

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
