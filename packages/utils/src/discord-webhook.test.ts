/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { describe, expect, it } from "vitest";
import { isDiscordWebhookUrl, parseDiscordWebhookErrors } from "./discord-webhook";

const TOKEN = "Ab3dEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIjKlMnOpQrStUvWxYz0123";
const URL = `https://discord.com/api/webhooks/123456789012345678/${TOKEN}`;

describe("isDiscordWebhookUrl", () => {
  it("accepts an exact Discord webhook URL, ignoring surrounding spaces", () => {
    expect(isDiscordWebhookUrl(URL)).toBe(true);
    expect(isDiscordWebhookUrl(` ${URL}\n`)).toBe(true);
  });

  it.each([
    URL.replace("https://", "http://"),
    URL.replace("discord.com", "discordapp.com"),
    URL.replace("discord.com", "ptb.discord.com"),
    `${URL}?wait=true`,
    `${URL}/slack`,
    "https://discord.com/channels/1/2",
    "https://example.com/webhook",
    "",
  ])("rejects %s", (value) => {
    expect(isDiscordWebhookUrl(value)).toBe(false);
  });
});

describe("parseDiscordWebhookErrors", () => {
  it("maps API field errors to the form", () => {
    expect(
      parseDiscordWebhookErrors({
        url: ["Enter a Discord webhook URL."],
        projects: "Select projects of this workspace.",
        events: ["Select at least one event."],
      })
    ).toEqual({
      url: "Enter a Discord webhook URL.",
      projects: "Select projects of this workspace.",
      events: "Select at least one event.",
    });
  });

  it("falls back to a form-level error", () => {
    expect(parseDiscordWebhookErrors({ error: "Not found." })).toEqual({ form: "Not found." });
    expect(parseDiscordWebhookErrors({ non_field_errors: ["Nope"] })).toEqual({ form: "Nope" });
  });

  it("returns nothing for bodies it does not understand", () => {
    expect(parseDiscordWebhookErrors(undefined)).toEqual({});
    expect(parseDiscordWebhookErrors("boom")).toEqual({});
    expect(parseDiscordWebhookErrors({ detail: 1 })).toEqual({});
  });
});
