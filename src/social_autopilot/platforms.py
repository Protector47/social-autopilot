"""Per-platform formatting rules.

Limits reflect each platform's published constraints as of late 2026. The
hashtag counts are the recommended maximums we enforce, which are tighter than
the hard limits on some platforms (Instagram itself caps posts at 5 hashtags).
"""

from __future__ import annotations

from dataclasses import dataclass

URL_WEIGHT_X = 23  # X counts every link as 23 characters after t.co wrapping


@dataclass(frozen=True)
class PlatformRules:
    name: str
    label: str
    max_chars: int
    max_hashtags: int
    hashtags_inline: bool
    line_breaks: bool
    tone: str
    supports_links: bool = True
    publishable: bool = False

    def describe(self) -> str:
        tags = "hashtag" if self.max_hashtags == 1 else "hashtags"
        return (
            f"{self.label}: up to {self.max_chars} characters, at most "
            f"{self.max_hashtags} {tags}, tone: {self.tone}"
        )


PLATFORMS: dict[str, PlatformRules] = {
    "linkedin": PlatformRules(
        name="linkedin",
        label="LinkedIn",
        max_chars=3000,
        max_hashtags=3,
        hashtags_inline=False,
        line_breaks=True,
        tone="professional, first person, specific lesson or result, short paragraphs",
        publishable=True,
    ),
    "x": PlatformRules(
        name="x",
        label="X",
        max_chars=280,
        max_hashtags=2,
        hashtags_inline=True,
        line_breaks=False,
        tone="punchy, one idea, no filler",
        publishable=True,
    ),
    "instagram": PlatformRules(
        name="instagram",
        label="Instagram",
        max_chars=2200,
        max_hashtags=5,
        hashtags_inline=False,
        line_breaks=True,
        tone="visual, conversational, hook in the first line before the fold",
        supports_links=False,
    ),
    "facebook": PlatformRules(
        name="facebook",
        label="Facebook",
        max_chars=2000,
        max_hashtags=2,
        hashtags_inline=False,
        line_breaks=True,
        tone="friendly, community oriented, invites comments",
    ),
    "threads": PlatformRules(
        name="threads",
        label="Threads",
        max_chars=500,
        max_hashtags=1,
        hashtags_inline=False,
        line_breaks=True,
        tone="casual, conversational, opinion forward",
    ),
    "bluesky": PlatformRules(
        name="bluesky",
        label="Bluesky",
        max_chars=300,
        max_hashtags=2,
        hashtags_inline=True,
        line_breaks=False,
        tone="direct, nerdy, no marketing speak",
    ),
}


def get_rules(platform: str) -> PlatformRules:
    key = platform.strip().lower()
    if key in ("twitter", "x.com"):
        key = "x"
    if key not in PLATFORMS:
        raise KeyError(f"unknown platform '{platform}', choose from {', '.join(PLATFORMS)}")
    return PLATFORMS[key]


def normalize_platforms(names: list[str] | None) -> list[str]:
    """Validate and dedupe platform names, preserving order."""
    if not names:
        return list(PLATFORMS)
    seen: list[str] = []
    for name in names:
        key = get_rules(name).name
        if key not in seen:
            seen.append(key)
    return seen
