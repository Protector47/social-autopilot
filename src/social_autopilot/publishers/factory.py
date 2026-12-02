from __future__ import annotations

from social_autopilot.platforms import get_rules
from social_autopilot.publishers.base import Publisher


def get_publisher(platform: str) -> Publisher:
    """Return the adapter for a platform. Raises PublisherUnavailable for missing keys."""
    name = get_rules(platform).name
    if name == "x":
        from social_autopilot.publishers.x import XPublisher

        return XPublisher()
    if name == "linkedin":
        from social_autopilot.publishers.linkedin import LinkedInPublisher

        return LinkedInPublisher()
    from social_autopilot.publishers.stubs import StubPublisher

    return StubPublisher(name)
