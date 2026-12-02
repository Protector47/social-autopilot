"""LinkedIn adapter using the UGC Posts API (/v2/ugcPosts).

Needs a member access token with the w_member_social scope in
LINKEDIN_ACCESS_TOKEN and the author URN (urn:li:person:<id> or
urn:li:organization:<id>) in LINKEDIN_AUTHOR_URN. Organization posts also
need w_organization_social and an admin role on the page.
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

LINKEDIN_UGC_URL = "https://api.linkedin.com/v2/ugcPosts"


def ugc_payload(author: str, text: str) -> dict:
    return {
        "author": author,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": text},
                "shareMediaCategory": "NONE",
            }
        },
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
    }


class LinkedInPublisher(Publisher):
    platform = "linkedin"

    def __init__(
        self,
        token: str | None = None,
        author_urn: str | None = None,
        session: Any = None,
        timeout: int = 30,
    ):
        self.token = token or os.environ.get("LINKEDIN_ACCESS_TOKEN", "")
        self.author = author_urn or os.environ.get("LINKEDIN_AUTHOR_URN", "")
        if not self.token:
            raise PublisherUnavailable("LINKEDIN_ACCESS_TOKEN is not set")
        if not self.author.startswith(("urn:li:person:", "urn:li:organization:")):
            raise PublisherUnavailable(
                "LINKEDIN_AUTHOR_URN must look like urn:li:person:<id> or urn:li:organization:<id>"
            )
        self.session = session or requests.Session()
        self.timeout = timeout

    def publish(self, text: str) -> PublishResult:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }
        try:
            resp = self.session.post(
                LINKEDIN_UGC_URL,
                headers=headers,
                json=ugc_payload(self.author, text),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise PublisherError(f"linkedin request failed: {type(exc).__name__}") from exc
        if resp.status_code not in (200, 201):
            raise PublisherError(describe_http_error("linkedin", resp))
        post_id = resp.headers.get("x-restli-id") or resp.headers.get("X-RestLi-Id") or ""
        if not post_id:
            try:
                post_id = str(resp.json().get("id", ""))
            except ValueError:
                post_id = ""
        if not post_id:
            raise PublisherError("linkedin API response did not include a post id")
        return PublishResult(
            remote_id=post_id, url=f"https://www.linkedin.com/feed/update/{post_id}/"
        )
