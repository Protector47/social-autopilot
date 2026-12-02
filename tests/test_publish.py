import datetime as dt

import pytest

from social_autopilot.publish import is_due, publish_approved, scheduled_datetime
from social_autopilot.publishers.base import (
    Publisher,
    PublisherError,
    PublisherUnavailable,
    PublishResult,
)
from social_autopilot.queue import Draft, DraftQueue

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)


class RecordingPublisher(Publisher):
    def __init__(self, platform, fail=None):
        self.platform = platform
        self.fail = fail
        self.sent: list[str] = []

    def publish(self, text):
        if self.fail:
            raise self.fail
        self.sent.append(text)
        return PublishResult(remote_id=str(len(self.sent)), url=f"https://example/{len(self.sent)}")


@pytest.fixture
def queue(tmp_path):
    q = DraftQueue(tmp_path / "queue.json")
    for i, platform in enumerate(["x", "linkedin", "x"]):
        q.add(
            Draft(
                id="",
                entry_id=f"e{i}",
                platform=platform,
                text=f"post {i}",
                scheduled_date="2026-12-07",
                scheduled_time="09:30",
                timezone="Asia/Karachi",
            )
        )
    q.save()
    return q


def factory_for(pubs):
    def factory(platform):
        return pubs.setdefault(platform, RecordingPublisher(platform))

    return factory


def test_nothing_published_without_approval(queue):
    pubs = {}
    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory_for(pubs))
    assert out == [] and pubs == {}


def test_dry_run_sends_nothing_and_keeps_state(queue):
    queue.approve(queue.drafts[0].id)
    pubs = {}
    out = publish_approved(queue, live=False, now=NOW, publisher_factory=factory_for(pubs))
    assert [o.action for o in out] == ["would_publish"]
    assert out[0].detail == "post 0"
    assert pubs == {}
    assert queue.drafts[0].status == "approved"


def test_live_publishes_only_approved(queue, tmp_path):
    queue.approve(queue.drafts[0].id)
    queue.approve(queue.drafts[1].id)
    pubs = {}
    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory_for(pubs))
    assert sorted(o.action for o in out) == ["published", "published"]
    assert pubs["x"].sent == ["post 0"] and pubs["linkedin"].sent == ["post 1"]
    reloaded = DraftQueue(tmp_path / "queue.json")
    assert reloaded.counts()["published"] == 2 and reloaded.counts()["draft"] == 1
    assert reloaded.drafts[0].remote_url.startswith("https://example/")


def test_edited_after_approval_is_skipped(queue):
    d = queue.drafts[0]
    queue.approve(d.id)
    d.text = "changed after approval"
    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory_for({}))
    assert out[0].action == "skipped" and "changed" in out[0].detail


def test_not_due_is_skipped_unless_ignored(queue):
    queue.approve(queue.drafts[0].id)
    early = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    out = publish_approved(queue, now=early)
    assert out[0].action == "skipped" and "scheduled" in out[0].detail
    out = publish_approved(queue, now=early, ignore_schedule=True)
    assert out[0].action == "would_publish"


def test_over_limit_text_is_skipped(queue):
    d = queue.drafts[0]
    queue.edit(d.id, "x" * 400)
    queue.approve(d.id)
    out = publish_approved(queue, now=NOW)
    assert out[0].action == "skipped" and "280" in out[0].detail


def test_api_error_marks_failed(queue):
    queue.approve(queue.drafts[0].id)
    pubs = {"x": RecordingPublisher("x", fail=PublisherError("x API returned 403"))}
    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory_for(pubs))
    assert out[0].action == "failed"
    assert queue.drafts[0].status == "failed" and "403" in queue.drafts[0].error


def test_missing_credentials_skip_without_failing(queue):
    queue.approve(queue.drafts[0].id)

    def factory(platform):
        raise PublisherUnavailable("X_USER_ACCESS_TOKEN is not set")

    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory)
    assert out[0].action == "skipped"
    assert queue.drafts[0].status == "approved"


def test_stub_platform_skips(queue):
    queue.approve(queue.drafts[0].id)
    pubs = {"x": RecordingPublisher("x", fail=PublisherUnavailable("not implemented"))}
    out = publish_approved(queue, live=True, now=NOW, publisher_factory=factory_for(pubs))
    assert out[0].action == "skipped" and queue.drafts[0].status == "approved"


def test_limit_and_platform_filter(queue):
    for d in queue.drafts:
        queue.approve(d.id)
    out = publish_approved(queue, now=NOW, limit=1)
    assert [o.action for o in out].count("would_publish") == 1
    assert any(o.detail == "run limit reached" for o in out)
    out = publish_approved(queue, now=NOW, platform="linkedin")
    assert [o.platform for o in out] == ["linkedin"]


def test_scheduled_datetime_uses_timezone():
    d = Draft(
        id="1",
        entry_id="e",
        platform="x",
        text="t",
        scheduled_date="2026-12-07",
        scheduled_time="09:30",
        timezone="Asia/Karachi",
    )
    when = scheduled_datetime(d)
    assert when.utcoffset() == dt.timedelta(hours=5)
    assert is_due(d, NOW)


def test_unknown_timezone_falls_back_to_utc():
    d = Draft(
        id="1",
        entry_id="e",
        platform="x",
        text="t",
        scheduled_date="2026-12-07",
        timezone="Mars/Olympus",
    )
    assert scheduled_datetime(d).utcoffset() == dt.timedelta(0)


def test_unscheduled_is_always_due():
    d = Draft(id="1", entry_id="e", platform="x", text="t")
    assert scheduled_datetime(d) is None and is_due(d, NOW)
