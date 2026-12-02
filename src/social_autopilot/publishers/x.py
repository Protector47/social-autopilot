"""X (Twitter) API v2 adapter.

Uses an OAuth 2.0 user context access token with the tweet.write, tweet.read,
and users.read scopes, passed in X_USER_ACCESS_TOKEN. App-only bearer tokens
cannot create posts. Getting the token (PKCE flow) is covered in the README.
"""

from __future__ import annotations

import os
from typing import Any

import requests

from social_autopilot.publishers.base import (
    Publisher,
    PublisherError,
    PublisherUnavailable,
    PublishResult,
    describe_http_error,
)

X_API_URL = "https://api.x.com/2/tweets"


class XPublisher(Publisher):
    platform = "x"

    def __init__(self, token: str | None = None, session: Any = None, timeout: int = 30):
        self.token = token or os.environ.get("X_USER_ACCESS_TOKEN", "")
        if not self.token:
            raise PublisherUnavailable("X_USER_ACCESS_TOKEN is not set")
        self.session = session or requests.Session()
        self.timeout = timeout

    def publish(self, text: str) -> PublishResult:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        try:
            resp = self.session.post(
                X_API_URL, headers=headers, json={"text": text}, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise PublisherError(f"x request failed: {type(exc).__name__}") from exc
        if resp.status_code not in (200, 201):
            raise PublisherError(describe_http_error("x", resp))
        post_id = str((resp.json().get("data") or {}).get("id", ""))
        if not post_id:
            raise PublisherError("x API response did not include a post id")
        return PublishResult(remote_id=post_id, url=f"https://x.com/i/web/status/{post_id}")
