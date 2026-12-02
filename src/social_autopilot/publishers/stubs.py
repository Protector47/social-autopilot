"""Platforms without a built-in adapter yet.

Each stub explains what the real integration needs, so the error is useful.
Approved drafts for these platforms can be exported with
`social-autopilot queue export` and posted by hand or by another tool.
"""

from __future__ import annotations

from social_autopilot.publishers.base import Publisher, PublisherUnavailable, PublishResult

STUB_NOTES = {
    "instagram": (
        "Instagram publishing needs a Business or Creator account linked to a Facebook "
        "Page, the Instagram Graph API, and an image or video for every post."
    ),
    "facebook": (
        "Facebook Page publishing needs a Page access token with pages_manage_posts "
        "from the Graph API."
    ),
    "threads": (
        "Threads publishing needs the Threads API with threads_content_publish and a "
        "two step container then publish flow."
    ),
    "bluesky": (
        "Bluesky publishing needs an app password and the AT Protocol "
        "com.atproto.repo.createRecord call."
    ),
}


class StubPublisher(Publisher):
    def __init__(self, platform: str):
        self.platform = platform

    def publish(self, text: str) -> PublishResult:
        note = STUB_NOTES.get(self.platform, "No adapter exists for this platform.")
        raise PublisherUnavailable(
            f"{self.platform} adapter is not implemented. {note} "
            "Export approved drafts with `social-autopilot queue export`."
        )
