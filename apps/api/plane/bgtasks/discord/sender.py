# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Post one message to a Discord webhook and say what happened.

The caller (a Celery task) decides about retrying; this only reports: sent, retry after N
seconds (429 or a transient failure), or failed for good (4xx: deleted webhook, bad payload).
Nothing returned or raised contains the webhook URL or its token.
"""

import json
from dataclasses import dataclass
from typing import Optional

import requests

from plane.utils.discord_webhook import is_discord_webhook_url, redact_discord_secrets

TIMEOUT = (5, 30)  # connect, read
MAX_ERROR = 500


@dataclass
class DeliveryResult:
    ok: bool
    status_code: Optional[int] = None
    # Seconds to wait before retrying; None when retrying would not help.
    retry_after: Optional[float] = None
    error: str = ""
    # Seconds until this webhook's rate-limit bucket refills, when Discord says it is empty.
    bucket_reset_after: Optional[float] = None
    response_body: str = ""


def _float(value):
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def post_message(url, payload, files=()):
    """Send `payload` (and image `files`) to the Discord webhook `url`."""
    if not is_discord_webhook_url(url):
        # Defence in depth: URLs are validated on save, but never send anywhere else.
        return DeliveryResult(ok=False, error="Not a Discord webhook URL.")

    # wait=true makes Discord validate and answer with the message instead of an empty 204, so
    # a rejected payload comes back as an error.
    target = f"{url}?wait=true"
    try:
        if files:
            multipart = [(f"files[{i}]", (f.filename, f.content, f.content_type)) for i, f in enumerate(files)]
            response = requests.post(
                target,
                data={"payload_json": json.dumps(payload)},
                files=multipart,
                timeout=TIMEOUT,
                allow_redirects=False,
            )
        else:
            response = requests.post(target, json=payload, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        # Exception text usually contains the URL; strip it before it goes anywhere.
        error = redact_discord_secrets(f"{type(exc).__name__}: {exc}", url, target)
        return DeliveryResult(ok=False, retry_after=10.0, error=error[:MAX_ERROR])

    body = redact_discord_secrets(response.text or "", url, target)[:2000]
    bucket = None
    if response.headers.get("X-RateLimit-Remaining") == "0":
        bucket = _float(response.headers.get("X-RateLimit-Reset-After"))

    if 200 <= response.status_code < 300:
        return DeliveryResult(ok=True, status_code=response.status_code, bucket_reset_after=bucket, response_body=body)

    message = _discord_message(response) or f"HTTP {response.status_code}"
    error = redact_discord_secrets(f"Discord responded {response.status_code}: {message}", url, target)[:MAX_ERROR]

    if response.status_code == 429:
        retry_after = _retry_after(response)
        return DeliveryResult(
            ok=False,
            status_code=429,
            retry_after=retry_after if retry_after is not None else 5.0,
            error=error,
            bucket_reset_after=retry_after,
            response_body=body,
        )
    if response.status_code >= 500:
        return DeliveryResult(
            ok=False, status_code=response.status_code, retry_after=15.0, error=error, response_body=body
        )
    if response.status_code == 404:
        error = "Discord says this webhook does not exist (deleted in Discord?). Update or remove it."
    return DeliveryResult(ok=False, status_code=response.status_code, error=error, response_body=body)


def _discord_message(response):
    try:
        data = response.json()
    except ValueError:
        return ""
    return str(data.get("message") or "") if isinstance(data, dict) else ""


def _retry_after(response):
    try:
        data = response.json()
    except ValueError:
        data = {}
    if isinstance(data, dict) and data.get("retry_after") is not None:
        return _float(data.get("retry_after"))
    return _float(response.headers.get("Retry-After"))
