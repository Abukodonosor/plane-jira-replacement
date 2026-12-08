# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest
import requests

from plane.bgtasks.discord.message import DiscordFile
from plane.bgtasks.discord.sender import post_message

pytestmark = pytest.mark.unit

TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123"
URL = f"https://discord.com/api/webhooks/123456789012345678/{TOKEN}"
PAYLOAD = {"embeds": [{"title": "x"}], "allowed_mentions": {"parse": []}}


def _response(status, body=None, headers=None, text=None):
    response = mock.Mock()
    response.status_code = status
    response.headers = headers or {}
    response.text = text if text is not None else ("" if body is None else str(body))
    response.json = mock.Mock(return_value=body) if body is not None else mock.Mock(side_effect=ValueError)
    return response


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_success_posts_json_with_wait(post):
    post.return_value = _response(200, {"id": "1"}, {"X-RateLimit-Remaining": "4"})
    result = post_message(URL, PAYLOAD)
    assert result.ok and result.bucket_reset_after is None
    args, kwargs = post.call_args
    assert args[0] == URL + "?wait=true"
    assert kwargs["json"] == PAYLOAD
    assert kwargs["allow_redirects"] is False


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_files_go_as_multipart(post):
    post.return_value = _response(200, {"id": "1"})
    post_message(URL, PAYLOAD, [DiscordFile("image-1.png", b"png", "image/png")])
    kwargs = post.call_args.kwargs
    assert "payload_json" in kwargs["data"]
    assert kwargs["files"] == [("files[0]", ("image-1.png", b"png", "image/png"))]


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_empty_bucket_is_reported(post):
    post.return_value = _response(204, None, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "1.5"})
    assert post_message(URL, PAYLOAD).bucket_reset_after == 1.5


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_429_uses_retry_after_from_body_then_header(post):
    post.return_value = _response(429, {"message": "You are being rate limited.", "retry_after": 2.5, "global": False})
    result = post_message(URL, PAYLOAD)
    assert not result.ok and result.retry_after == 2.5 and result.status_code == 429

    post.return_value = _response(429, None, {"Retry-After": "7"}, text="")
    assert post_message(URL, PAYLOAD).retry_after == 7.0


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_5xx_and_network_errors_are_retryable(post):
    post.return_value = _response(502, None, text="bad gateway")
    assert post_message(URL, PAYLOAD).retry_after is not None

    post.side_effect = requests.ConnectionError(f"Max retries exceeded with url: {URL}?wait=true")
    result = post_message(URL, PAYLOAD)
    assert result.retry_after is not None
    assert TOKEN not in result.error and URL not in result.error


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_4xx_is_permanent_with_a_clear_message(post):
    post.return_value = _response(404, {"message": "Unknown Webhook", "code": 10015})
    result = post_message(URL, PAYLOAD)
    assert not result.ok and result.retry_after is None
    assert "does not exist" in result.error

    post.return_value = _response(400, {"message": "Invalid Form Body", "code": 50035})
    result = post_message(URL, PAYLOAD)
    assert result.retry_after is None and "Invalid Form Body" in result.error


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_never_posts_anywhere_but_a_discord_webhook(post):
    result = post_message("https://hooks.example.com/x", PAYLOAD)
    assert not result.ok
    post.assert_not_called()


@mock.patch("plane.bgtasks.discord.sender.requests.post")
def test_echoed_token_in_a_response_is_redacted(post):
    post.return_value = _response(400, {"message": f"bad {TOKEN}"}, text=f'{{"message": "bad {TOKEN}"}}')
    result = post_message(URL, PAYLOAD)
    assert TOKEN not in result.error and TOKEN not in result.response_body
