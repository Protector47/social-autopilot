import datetime as dt
import json

import pytest

from conftest import FakeLLM
from social_autopilot.config import parse_config
from social_autopilot.pipeline import PipelineError, config_fingerprint, run_pipeline
from social_autopilot.publishers.base import Publisher, PublishResult
from social_autopilot.queue import DraftQueue

LATER = dt.datetime(2027, 6, 1, tzinfo=dt.timezone.utc)


class Recorder(Publisher):
    def __init__(self):
        self.sent = []

    def publish(self, text):
        self.sent.append(text)
        return PublishResult(remote_id="1", url="https://example/1")


def test_full_offline_run(config):
    messages = []
    result = run_pipeline(config, on_progress=messages.append)
    sd = config.state_dir
    assert result.entries == 6
    assert result.drafts_added == 36
    assert result.queue_counts["draft"] == 36
    assert result.publish == []
    assert (sd / "calendar.md").exists() and (sd / "queue.json").exists()
    assert len(list((sd / "packs").glob("*.json"))) == 6
    assert result.analytics_path == sd / "analytics.md"
    assert any(m.startswith("analytics:") for m in messages)


def test_rerun_resumes_and_adds_nothing(config):
    run_pipeline(config)
    second = run_pipeline(config)
    assert second.drafts_added == 0
    assert {"calendar", "drafts"} <= set(second.skipped_steps)


def test_interrupted_run_resumes_per_entry(config, monkeypatch):
    import social_autopilot.pipeline as pl

    real = pl.drafts_for_entry
    calls = {"n": 0}

    def flaky(cfg, entry, llm):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return real(cfg, entry, llm)

    monkeypatch.setattr(pl, "drafts_for_entry", flaky)
    with pytest.raises(KeyboardInterrupt):
        run_pipeline(config)
    state = json.loads((config.state_dir / "pipeline.json").read_text())
    assert len(state["entries_done"]) == 2

    monkeypatch.setattr(pl, "drafts_for_entry", real)
    result = run_pipeline(config)
    assert result.resumed_entries == 2
    assert result.drafts_added == 24
    assert DraftQueue(config.state_dir / "queue.json").counts()["draft"] == 36


def test_changed_config_requires_restart(config, raw_config, tmp_path):
    run_pipeline(config)
    raw_config["calendar"]["weeks"] = 3
    changed = parse_config(raw_config, base_dir=tmp_path)
    assert config_fingerprint(changed) != config_fingerprint(config)
    with pytest.raises(PipelineError, match="--restart"):
        run_pipeline(changed)
    result = run_pipeline(changed, restart=True)
    assert result.entries == 9


def test_restart_drops_stale_drafts_but_keeps_approved(config, raw_config, tmp_path):
    run_pipeline(config)
    queue = DraftQueue(config.state_dir / "queue.json")
    keep = queue.drafts[0]
    queue.approve(keep.id)
    queue.save()

    raw_config["calendar"]["start"] = "2027-01-04"
    moved = parse_config(raw_config, base_dir=tmp_path)
    run_pipeline(moved, restart=True)
    queue = DraftQueue(config.state_dir / "queue.json")
    assert queue.get(keep.id).status == "approved"
    assert all(d.scheduled_date >= "2027-01-04" for d in queue.filter(status="draft"))


def test_live_publish_after_approval(config):
    run_pipeline(config, stop_after="drafts")
    queue = DraftQueue(config.state_dir / "queue.json")
    target = queue.filter(platform="linkedin")[0]
    queue.approve(target.id)
    queue.save()
    rec = Recorder()
    result = run_pipeline(config, live=True, now=LATER, publisher_factory=lambda p: rec)
    assert rec.sent == [target.text]
    assert result.queue_counts["published"] == 1


def test_dry_run_pipeline_never_calls_publisher(config):
    run_pipeline(config, stop_after="drafts")
    queue = DraftQueue(config.state_dir / "queue.json")
    queue.approve(queue.drafts[0].id)
    queue.save()

    def boom(platform):
        raise AssertionError("publisher must not be built in dry run")

    result = run_pipeline(config, ignore_schedule=True, publisher_factory=boom)
    assert [o.action for o in result.publish] == ["would_publish"]


def test_stop_after_calendar(config):
    result = run_pipeline(config, stop_after="calendar")
    assert result.entries == 6
    assert not (config.state_dir / "queue.json").exists()


def test_unknown_stop_after(config):
    with pytest.raises(PipelineError):
        run_pipeline(config, stop_after="lunch")


def test_pipeline_with_llm_uses_model_output(config):
    def router(prompt):
        if "distinct post ideas" in prompt:
            return json.dumps(
                [{"topic": f"Model idea {i}", "angle": "a", "format": "text"} for i in range(6)]
            )
        return ""

    run_pipeline(config, llm=FakeLLM(router=router), stop_after="drafts")
    queue = DraftQueue(config.state_dir / "queue.json")
    assert {d.topic for d in queue.drafts} == {f"Model idea {i}" for i in range(6)}
