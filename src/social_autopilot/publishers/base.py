from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class PublisherError(RuntimeError):
    """The platform rejected the post or the request failed."""


class PublisherUnavailable(PublisherError):
    """The adapter is a stub or credentials are missing."""


@dataclass
class PublishResult:
    remote_id: str
    url: str


class Publisher(ABC):
    platform = "base"

    @abstractmethod
    def publish(self, text: str) -> PublishResult:
        """Send one text post and return its id and URL."""


def describe_http_error(platform: str, resp) -> str:
    """Build an error message from a response without echoing request headers."""
    detail = ""
    try:
        body = resp.json()
        detail = str(body.get("detail") or body.get("message") or body.get("title") or body)
    except ValueError:
        detail = (resp.text or "")[:300]
    return f"{platform} API returned {resp.status_code}: {detail[:300]}"
