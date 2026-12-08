# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import logging
from urllib.parse import urlparse

# Third party imports
from rest_framework import serializers

# Django imports
from django.conf import settings

# Module imports
from .base import DynamicBaseSerializer
from plane.db.models import Webhook, WebhookLog
from plane.db.models.webhook import validate_domain, validate_schema
from plane.utils.ip_address import validate_url
from plane.utils.discord_webhook import (
    INVALID_URL_MESSAGE,
    is_discord_webhook_url,
    looks_like_discord_url,
    mask_discord_webhook_url,
)

logger = logging.getLogger(__name__)


class WebhookSerializer(DynamicBaseSerializer):
    url = serializers.URLField(validators=[validate_schema, validate_domain])

    def validate_url(self, value):
        # Discord webhook URLs are returned masked (their path holds a token). An update that
        # sends the masked value back means "unchanged".
        if self.instance and is_discord_webhook_url(self.instance.url):
            if value == mask_discord_webhook_url(self.instance.url):
                return self.instance.url
        # On Discord hosts only an exact webhook URL is accepted (those get formatted messages).
        if looks_like_discord_url(value) and not is_discord_webhook_url(value):
            raise serializers.ValidationError(INVALID_URL_MESSAGE)
        return value

    def _validate_webhook_url(self, url):
        """Validate a webhook URL against SSRF and disallowed domain rules."""
        try:
            validate_url(
                url,
                allowed_ips=settings.WEBHOOK_ALLOWED_IPS,
                allowed_hosts=settings.WEBHOOK_ALLOWED_HOSTS,
            )
        except ValueError as e:
            # Log the host only: a webhook URL can carry a credential in its path.
            logger.warning("Webhook URL validation failed for host %s: %s", urlparse(url).hostname, e)
            raise serializers.ValidationError({"url": "Invalid or disallowed webhook URL."})

        hostname = (urlparse(url).hostname or "").rstrip(".").lower()

        # Hosts explicitly trusted via WEBHOOK_ALLOWED_HOSTS bypass the
        # disallowed-domain check — they're already trusted for SSRF, so
        # the loop-back guard would only get in the way of legitimate
        # sibling services that share a parent domain with Plane.
        if hostname in settings.WEBHOOK_ALLOWED_HOSTS:
            return

        request = self.context.get("request")
        disallowed_domains = list(settings.WEBHOOK_DISALLOWED_DOMAINS)
        if request:
            request_host = request.get_host().split(":")[0].rstrip(".").lower()
            disallowed_domains.append(request_host)

        if any(hostname == domain or hostname.endswith("." + domain) for domain in disallowed_domains):
            raise serializers.ValidationError({"url": "URL domain or its subdomain is not allowed."})

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # secret_key is the HMAC signing secret. It is only revealed on creation
        # and secret regeneration (opt-in via the show_secret_key context flag),
        # never on list/retrieve/update.
        #
        # This context flag is the enforcement point for secret_key; the fields=
        # allowlists in views/webhook/base.py are defence in depth.
        if not self.context.get("show_secret_key"):
            data.pop("secret_key", None)
        if is_discord_webhook_url(data.get("url")):
            data["url"] = mask_discord_webhook_url(data["url"])
        return data

    def create(self, validated_data):
        url = validated_data.get("url", None)
        self._validate_webhook_url(url)
        return Webhook.objects.create(**validated_data)

    def update(self, instance, validated_data):
        url = validated_data.get("url", None)
        if url:
            self._validate_webhook_url(url)
        return super().update(instance, validated_data)

    class Meta:
        model = Webhook
        fields = "__all__"
        read_only_fields = ["workspace", "secret_key", "deleted_at"]


class WebhookLogSerializer(DynamicBaseSerializer):
    class Meta:
        model = WebhookLog
        fields = "__all__"
        read_only_fields = ["workspace", "webhook"]
