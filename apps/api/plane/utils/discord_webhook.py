# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discord webhook URLs: strict validation, masking and redaction.

A Discord webhook URL is a bearer credential: `/api/webhooks/<id>/<token>` lets anyone post to
the channel. So only the exact shape below is accepted (no other host, port, path, query or
fragment, which also keeps the SSRF surface to discord.com), and nothing that leaves Plane
(API responses, logs, delivery errors) may contain the token.
"""

import hashlib
import re
from urllib.parse import urlsplit

_DISCORD_WEBHOOK_RE = re.compile(
    r"^https://discord\.com/api/webhooks/(?P<id>\d{17,20})/(?P<token>[A-Za-z0-9_-]{60,100})$"
)
# Any webhook-looking URL (including other Discord hosts and API versions), for redaction.
_ANY_DISCORD_WEBHOOK_RE = re.compile(
    r"https?://[A-Za-z0-9.-]*discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[A-Za-z0-9_-]+", re.IGNORECASE
)
_DISCORD_HOSTS = ("discord.com", "discordapp.com")

INVALID_URL_MESSAGE = "Enter a Discord webhook URL like https://discord.com/api/webhooks/<id>/<token>."
REDACTED = "<discord-webhook-url>"


def is_discord_webhook_url(url):
    """True only for `https://discord.com/api/webhooks/<id>/<token>`, nothing more or less."""
    return isinstance(url, str) and bool(_DISCORD_WEBHOOK_RE.match(url))


def looks_like_discord_url(url):
    """True for any URL on a Discord host, valid webhook or not. Such URLs must be exact
    webhook URLs; anything else on these hosts is rejected rather than treated as a plain
    JSON webhook."""
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in _DISCORD_HOSTS)


def validate_discord_webhook_url(url):
    """Return the URL stripped of surrounding whitespace, or raise ValueError (whose message
    never contains the URL)."""
    value = (url or "").strip()
    if not is_discord_webhook_url(value):
        raise ValueError(INVALID_URL_MESSAGE)
    return value


def mask_discord_webhook_url(url):
    """What admins see: the webhook id (not secret) and a hidden token."""
    match = _DISCORD_WEBHOOK_RE.match(url or "")
    if not match:
        return "https://discord.com/api/webhooks/****"
    return f"https://discord.com/api/webhooks/{match.group('id')}/****"


def discord_webhook_fingerprint(url):
    """Stable digest for duplicate detection without keeping the URL in the clear."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def redact_discord_secrets(text, *urls):
    """Remove the given URLs, their tokens and any Discord webhook URL from `text`."""
    text = "" if text is None else str(text)
    for url in urls:
        if not url:
            continue
        text = text.replace(url, REDACTED)
        match = _DISCORD_WEBHOOK_RE.match(url)
        if match:
            text = text.replace(match.group("token"), "****")
    return _ANY_DISCORD_WEBHOOK_RE.sub(REDACTED, text)
