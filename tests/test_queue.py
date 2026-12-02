import pytest

from social_autopilot.queue import Draft, DraftQueue, QueueError, text_hash


def make(entry="e1", platform="x", text="hello"):
    return Draft(id="", entry_id=entry, platform=platform, text=text, scheduled_date="2026-12-07")


@pytest.fixture
def queue(tmp_path):
    return DraftQueue(tmp_path / "queue.json")


def test_add_assigns_id_and_persists(queue, tmp_path):
    draft, added = queue.add(make())
    assert added and len(draft.id) == 8 and draft.status == "draft" and draft.created_at
    queue.save()
    again = DraftQueue(tmp_path / "queue.json")
    assert again.get(draft.id).text == "hello"


def test_add_does_not_overwrite_existing(queue):
    first, _ = queue.add(make(text="original"))
    queue.edit(first.id, "human edit")
    _, added = queue.add(make(text="regenerated"))
    assert not added
    assert queue.get(first.id).text == "human edit"


def test_replace_drafts_only_touches_draft_status(queue):
    d, _ = queue.add(make(text="v1"))
    queue.add(make(text="v2"), replace_drafts=True)
    assert queue.get(d.id).text == "v2"
    queue.approve(d.id)
    queue.add(make(text="v3"), replace_drafts=True)
    assert queue.get(d.id).text == "v2"


def test_approve_records_hash(queue):
    d, _ = queue.add(make())
    queue.approve(d.id)
    assert d.status == "approved" and d.approved_hash == text_hash("hello")
    assert d.approval_valid


def test_edit_revokes_approval(queue):
    d, _ = queue.add(make())
    queue.approve(d.id)
    queue.edit(d.id, "changed")
    assert d.status == "draft" and not d.approval_valid


def test_tampered_text_invalidates_approval(queue):
    d, _ = queue.add(make())
    queue.approve(d.id)
    d.text = "sneaky change"
    assert not d.approval_valid


def test_prefix_lookup_and_errors(queue):
    d, _ = queue.add(make())
    assert queue.get(d.id[:4]) is d
    with pytest.raises(QueueError, match="no draft"):
        queue.get("zzzzzzzz")


def test_ambiguous_prefix(queue):
    queue.drafts = [make(), make(entry="e2")]
    queue.drafts[0].id, queue.drafts[1].id = "abc11111", "abc22222"
    with pytest.raises(QueueError, match="ambiguous"):
        queue.get("abc")


def test_published_is_final(queue):
    d, _ = queue.add(make())
    queue.approve(d.id)
    queue.mark_published(d, "1", "https://x.com/i/web/status/1")
    for action in (queue.approve, queue.reject):
        with pytest.raises(QueueError, match="already published"):
            action(d.id)
    with pytest.raises(QueueError):
        queue.edit(d.id, "x")


def test_mark_failed_clears_approval(queue):
    d, _ = queue.add(make())
    queue.approve(d.id)
    queue.mark_failed(d, "boom")
    assert d.status == "failed" and d.error == "boom" and not d.approval_valid


def test_edit_rejects_empty(queue):
    d, _ = queue.add(make())
    with pytest.raises(QueueError, match="empty"):
        queue.edit(d.id, "   ")


def test_filter_and_counts(queue):
    a, _ = queue.add(make(entry="a", platform="x"))
    queue.add(make(entry="b", platform="linkedin"))
    queue.approve(a.id)
    assert [d.platform for d in queue.filter(status="draft")] == ["linkedin"]
    assert [d.id for d in queue.filter(platform="x")] == [a.id]
    assert queue.counts()["approved"] == 1 and queue.counts()["draft"] == 1
    with pytest.raises(QueueError):
        queue.filter(status="pending")


def test_prune_drafts_keeps_reviewed_items(queue):
    a, _ = queue.add(make(entry="old1"))
    b, _ = queue.add(make(entry="old2"))
    queue.add(make(entry="new"))
    queue.approve(b.id)
    removed = queue.prune_drafts({"new"})
    assert removed == 1
    assert {d.entry_id for d in queue.drafts} == {"old2", "new"}
    assert a not in queue.drafts


def test_from_dict_ignores_unknown_keys():
    d = Draft.from_dict({"id": "1", "entry_id": "e", "platform": "x", "text": "t", "extra": 5})
    assert d.text == "t"
