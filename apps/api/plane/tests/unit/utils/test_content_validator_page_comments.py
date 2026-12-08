# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
The HTML sanitiser must keep the attributes page comments rely on: the inline comment anchor
in a page's HTML copy (used for version restore, duplicate and export) and @mentions in
comments. nh3 has no data-* wildcard, so they are allowed by name.
"""

import pytest

from plane.utils.content_validator import validate_html_content


@pytest.mark.unit
class TestPageCommentAttributesSurviveSanitising:
    @pytest.mark.parametrize(
        "html",
        [
            '<p>see <span data-comment-id="c1a2">this part</span></p>',
            '<p>hi <span data-mention-user-id="6e2a20dd-e2b4-4c3e-9a51-1d2f3c4b5a69">@dana</span></p>',
        ],
    )
    def test_attribute_is_kept(self, html):
        is_valid, _, sanitized = validate_html_content(html)

        assert is_valid
        assert sanitized == html

    def test_scripts_are_still_removed_around_them(self):
        _, _, sanitized = validate_html_content(
            '<p><span data-comment-id="c1" onclick="alert(1)">x</span><script>alert(1)</script></p>'
        )

        assert 'data-comment-id="c1"' in sanitized
        assert "onclick" not in sanitized and "<script" not in sanitized
