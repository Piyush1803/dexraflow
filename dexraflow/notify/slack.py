"""Post to Slack through an incoming webhook (SLACK_WEBHOOK_URL).

A message is one coloured attachment: what happened, the facts in two columns, the next
step, and a small footer. If Slack rejects it, the plain text is posted instead.
"""
from __future__ import annotations

import logging
import os

import requests

from ..capabilities import RICH_MESSAGES, SEND_MESSAGE
from .base import Notifier

log = logging.getLogger("dexraflow.slack")
COLOURS = {"fixed": "#0b6e69", "approval": "#e8962e", "alert": "#b8322b", "quiet": "#7c8e8a"}


def attachment(text: str, card: dict) -> dict:
    blocks: list[dict] = [{"type": "section", "text": {"type": "mrkdwn", "text": f"*{card['title']}*\n{card['sentence']}"}}]
    facts = [f"*{label}*\n{value}" for label, value in card.get("facts") or [] if value]
    if facts:
        blocks.append({"type": "section", "fields": [{"type": "mrkdwn", "text": f} for f in facts[:10]]})
    if card.get("next_step"):
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": card["next_step"]}})
    if card.get("footer"):
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": card["footer"]}]})
    return {"color": COLOURS.get(card.get("colour", "quiet"), COLOURS["quiet"]), "fallback": text, "blocks": blocks}


class SlackNotifier(Notifier):
    name = "slack"
    status = "official"
    capabilities = frozenset({SEND_MESSAGE, RICH_MESSAGES})   # an incoming webhook posts to its own channel
    env_vars = ("SLACK_WEBHOOK_URL",)

    def __init__(self, webhook_url: str | None = None, post=requests.post):
        self.url = webhook_url or os.environ.get("SLACK_WEBHOOK_URL", "")
        self._post = post
        self.last_error: str | None = None    # the error code of the last failed send, for the run report

    def ready(self) -> bool:
        return bool(self.url)

    def send(self, text: str, card: dict | None = None, to: str | None = None) -> bool:
        """Never raises. A message Slack did not take is not retried here: the engine keeps
        it and sends it at the start of the next run, which also respects a rate limit."""
        if not self.url:
            return False
        self.last_error = None
        try:
            if card:
                body: dict = {"attachments": [attachment(text, card)]}
                if card.get("mention"):          # outside the card, so Slack alerts the person tagged
                    body["text"] = f"{card['mention']} {card['title']}"
                r = self._post(self.url, json=body, timeout=20)
                if r.status_code < 400:
                    return True
                log.warning("Slack rejected the structured message (HTTP %s); sending plain text", r.status_code)
            r = self._post(self.url, json={"text": text}, timeout=20)
        except requests.RequestException as e:      # no network, a timeout: the webhook address is never logged
            self.last_error = "DX501"
            log.error("code=DX501 Slack could not be reached (%s)", type(e).__name__)
            return False
        if r.status_code >= 400:
            self.last_error = "DX401" if r.status_code == 429 else "DX203" if r.status_code in (403, 404, 410) else "DX501"
            log.error("code=%s Slack webhook returned HTTP %s", self.last_error, r.status_code)
        return r.status_code < 400
