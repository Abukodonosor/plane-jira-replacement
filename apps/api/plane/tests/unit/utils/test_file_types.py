# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest import mock

import pytest

from plane.utils.file_types import (
    SAFE_DOWNLOAD_CONTENT_TYPE,
    declared_content_type,
    file_too_large_message,
    storage_content_type,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "value,expected",
    [
        ("image/PNG", "image/png"),
        ("text/plain; charset=utf-8", "text/plain"),
        ("application/vnd.ms-excel", "application/vnd.ms-excel"),
        ("", SAFE_DOWNLOAD_CONTENT_TYPE),
        (None, SAFE_DOWNLOAD_CONTENT_TYPE),
        (123, SAFE_DOWNLOAD_CONTENT_TYPE),
        ("not a type", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("text/html\r\nX-Evil: 1", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("a/" + "b" * 200, SAFE_DOWNLOAD_CONTENT_TYPE),
    ],
)
def test_declared_type_is_a_clean_label(value, expected):
    assert declared_content_type(value) == expected


@pytest.mark.parametrize(
    "declared,stored",
    [
        ("image/png", "image/png"),
        ("image/jpeg", "image/jpeg"),
        ("image/webp", "image/webp"),
        ("image/svg+xml", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("text/html", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("application/javascript", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("application/pdf", SAFE_DOWNLOAD_CONTENT_TYPE),
        ("", SAFE_DOWNLOAD_CONTENT_TYPE),
    ],
)
def test_only_safe_images_keep_their_type_in_storage(declared, stored):
    assert storage_content_type(declared) == stored


def test_size_message_uses_the_configured_limit(settings):
    settings.FILE_SIZE_LIMIT = 50 * 1024 * 1024
    assert file_too_large_message() == "The file is larger than the 50 MB limit."
    settings.FILE_SIZE_LIMIT = 5242880
    assert file_too_large_message() == "The file is larger than the 5 MB limit."


@pytest.mark.parametrize(
    "disposition,content_type,expected_type,expected_disposition",
    [
        ("inline", "image/png", "image/png", "inline"),
        ("inline", "image/svg+xml", SAFE_DOWNLOAD_CONTENT_TYPE, "attachment"),
        ("inline", "text/html", SAFE_DOWNLOAD_CONTENT_TYPE, "attachment"),
        ("attachment", "image/png", SAFE_DOWNLOAD_CONTENT_TYPE, "attachment"),
        ("attachment", None, SAFE_DOWNLOAD_CONTENT_TYPE, "attachment"),
    ],
)
def test_downloads_are_never_rendered(disposition, content_type, expected_type, expected_disposition):
    from plane.settings.storage import S3Storage

    with mock.patch("plane.settings.storage.boto3.client") as client:
        storage = S3Storage()
        storage.generate_presigned_url(
            "ws/key-file", disposition=disposition, filename="f.bin", content_type=content_type
        )
        params = client.return_value.generate_presigned_url.call_args.kwargs["Params"]
    assert params["ResponseContentType"] == expected_type
    assert params["ResponseContentDisposition"].startswith(expected_disposition)
