"""Send approved drafts. Dry run unless live=True."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from social_autopilot.platforms import get_rules
from social_autopilot.publishers.base import Publisher, PublisherError, PublisherUnavailable
from social_autopilot.publishers.factory import get_publisher
from social_autopilot.queue import Draft, DraftQueue
from social_autopilot.rewriter import measure


@dataclass
class PublishOutcome:
    draft_id: str
    platform: str
    action: str  # would_publish, published, skipped, failed
    detail: str = ""


def scheduled_datetime(draft: Draft) -> dt.datetime | None:
    if not draft.scheduled_date:
        return None
    try:
        tz = ZoneInfo(draft.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = dt.timezone.utc
    time = draft.scheduled_time or "00:00"
    naive = dt.datetime.fromisoformat(f"{draft.scheduled_date}T{time}")
    return naive.replace(tzinfo=tz)


def is_due(draft: Draft, now: dt.datetime) -> bool:
    when = scheduled_datetime(draft)
    return when is None or when <= now


def publish_approved(
    queue: DraftQueue,
    *,
    live: bool = False,
    platform: str | None = None,
    ignore_schedule: bool = False,
    limit: int = 10,
    now: dt.datetime | None = None,
    publisher_factory: Callable[[str], Publisher] = get_publisher,
) -> list[PublishOutcome]:
    """Publish approved, due drafts.

    Safety rules, in order: only status 'approved'; the approval hash must
    match the current text; the text must fit the platform limit; the
    scheduled time must have passed unless ignore_schedule is set. In dry run
    nothing is sent and the queue is not modified.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    outcomes: list[PublishOutcome] = []
    publishers: dict[str, Publisher | Exception] = {}
    sent = 0
    for draft in queue.filter(status="approved", platform=platform):
        if sent >= limit:
            outcomes.append(
                PublishOutcome(draft.id, draft.platform, "skipped", "run limit reached")
            )
            continue
        if not draft.approval_valid:
            outcomes.append(
                PublishOutcome(draft.id, draft.platform, "skipped", "text changed after approval")
            )
            continue
        rules = get_rules(draft.platform)
        if measure(rules, draft.text) > rules.max_chars:
            outcomes.append(
                PublishOutcome(
                    draft.id, draft.platform, "skipped", f"over {rules.max_chars} characters"
                )
            )
            continue
        if not ignore_schedule and not is_due(draft, now):
            when = scheduled_datetime(draft)
            outcomes.append(
                PublishOutcome(draft.id, draft.platform, "skipped", f"scheduled for {when}")
            )
            continue
        if not live:
            outcomes.append(PublishOutcome(draft.id, draft.platform, "would_publish", draft.text))
            sent += 1
            continue

        if draft.platform not in publishers:
            try:
                publishers[draft.platform] = publisher_factory(draft.platform)
            except PublisherUnavailable as exc:
                publishers[draft.platform] = exc
        pub = publishers[draft.platform]
        if isinstance(pub, Exception):
            outcomes.append(PublishOutcome(draft.id, draft.platform, "skipped", str(pub)))
            continue
        try:
            result = pub.publish(draft.text)
        except PublisherUnavailable as exc:
            outcomes.append(PublishOutcome(draft.id, draft.platform, "skipped", str(exc)))
            continue
        except PublisherError as exc:
            queue.mark_failed(draft, str(exc))
            queue.save()
            outcomes.append(PublishOutcome(draft.id, draft.platform, "failed", str(exc)))
            continue
        queue.mark_published(draft, result.remote_id, result.url)
        queue.save()
        sent += 1
        outcomes.append(PublishOutcome(draft.id, draft.platform, "published", result.url))
    return outcomes
