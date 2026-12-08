# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Content types for user files (attachments on work items and pages).

Any file type may be uploaded: screenshots, text, spreadsheets, archives, binaries. What
keeps that safe is how files are stored and served, not which types are allowed:

  - the type the browser reports is kept only as a label (`attributes.type`), for icons and
    file names; it never reaches storage or a response header;
  - in storage, only images from INLINE_SAFE_MIME_TYPES keep their own type; everything else
    (HTML, SVG, scripts, executables...) is stored as `application/octet-stream`;
  - downloads are `Content-Disposition: attachment` with `application/octet-stream`
    (S3Storage.generate_presigned_url), and the proxy adds `X-Content-Type-Options: nosniff`,
    so nothing but a safe image is ever rendered by the browser.
"""

import re

from django.conf import settings

SAFE_DOWNLOAD_CONTENT_TYPE = "application/octet-stream"

# RFC 6838 type/subtype tokens, lowercase; anything else is not a content type.
_CONTENT_TYPE_RE = re.compile(r"^[a-z0-9][a-z0-9!#$&^_.+-]{0,63}/[a-z0-9][a-z0-9!#$&^_.+-]{0,63}$")


def declared_content_type(value):
    """The client's reported type, cleaned to a plain `type/subtype` label, or the generic
    binary type when it is missing or malformed."""
    if not isinstance(value, str):
        return SAFE_DOWNLOAD_CONTENT_TYPE
    value = value.split(";")[0].strip().lower()
    return value if _CONTENT_TYPE_RE.match(value) else SAFE_DOWNLOAD_CONTENT_TYPE


def storage_content_type(declared):
    """The type a file is stored (and could ever be served) with: a safe image keeps its own
    type so it can be previewed inline; anything else is plain binary."""
    declared = declared_content_type(declared)
    return declared if declared in settings.INLINE_SAFE_MIME_TYPES else SAFE_DOWNLOAD_CONTENT_TYPE


def file_too_large_message():
    """The size limit, in MB as admins configure it (FILE_SIZE_LIMIT, in bytes)."""
    limit_mb = settings.FILE_SIZE_LIMIT / (1024 * 1024)
    return f"The file is larger than the {limit_mb:g} MB limit."
