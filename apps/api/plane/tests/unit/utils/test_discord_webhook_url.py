# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.utils.discord_webhook import (
    REDACTED,
    discord_webhook_fingerprint,
    is_discord_webhook_url,
    looks_like_discord_url,
    mask_discord_webhook_url,
    redact_discord_secrets,
    validate_discord_webhook_url,
)

pytestmark = pytest.mark.unit

TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"


def test_accepts_exact_discord_webhook_url():
    assert is_discord_webhook_url(URL)
    assert validate_discord_webhook_url(f"  {URL}\n") == URL


@pytest.mark.parametrize(
    "url",
    [
        URL.replace("https://", "http://"),
        URL.replace("discord.com", "discordapp.com"),
        URL.replace("discord.com", "ptb.discord.com"),
        URL.replace("discord.com", "discord.com.evil.example"),
        URL.replace("discord.com", "discord.com:443"),
        URL.replace("discord.com", "user@discord.com"),
        URL.replace("/api/webhooks/", "/api/v10/webhooks/"),
        URL + "/slack",
        URL + "?wait=true",
        URL + "#x",
        URL + "/",
        "https://discord.com/api/webhooks/123/short",
        "https://discord.com/api/webhooks/notanid/" + TOKEN,
        "https://example.com/api/webhooks/123456789012345678/" + TOKEN,
        "",
        None,
    ],
)
def test_rejects_anything_else(url):
    assert not is_discord_webhook_url(url)
    with pytest.raises(ValueError) as exc:
        validate_discord_webhook_url(url)
    # The message never echoes what was submitted.
    if url:
        assert url not in str(exc.value)


def test_recognises_discord_hosts():
    assert looks_like_discord_url("https://discord.com/channels/1/2")
    assert looks_like_discord_url("https://canary.discord.com/x")
    assert looks_like_discord_url("https://discordapp.com/x")
    assert not looks_like_discord_url("https://notdiscord.com/x")
    assert not looks_like_discord_url("https://hooks.example.com/discord.com")


def test_mask_hides_the_token():
    masked = mask_discord_webhook_url(URL)
    assert masked == "https://discord.com/api/webhooks/123456789012345678/****"
    assert TOKEN not in masked


def test_fingerprint_is_stable_and_not_the_url():
    assert discord_webhook_fingerprint(URL) == discord_webhook_fingerprint(URL)
    assert TOKEN not in discord_webhook_fingerprint(URL)
    assert len(discord_webhook_fingerprint(URL)) == 64


def test_redaction_removes_url_token_and_any_webhook_url():
    text = (
        f"HTTPSConnectionPool: Max retries exceeded with url: {URL}?wait=true; token {TOKEN}; "
        "other https://canary.discord.com/api/v9/webhooks/1/abc"
    )
    redacted = redact_discord_secrets(text, URL)
    assert TOKEN not in redacted
    assert "canary.discord.com/api" not in redacted
    assert REDACTED in redacted
