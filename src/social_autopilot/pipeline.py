"""End to end run from one YAML config, resumable after an interruption.

Steps: calendar, drafts (pack + variants per entry, saved per entry), queue
summary, publish (dry run unless live), analytics (when a CSV is configured).
Progress is written to <state_dir>/pipeline.json after every unit of work, so
re-running the same command picks up where it stopped. A changed config is
refused until --restart is passed, which avoids mixing two plans.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from social_autopilot.analytics import analyze, report_markdown
from social_autopilot.calendar import CalendarEntry, build_calendar, calendar_markdown
from social_autopilot.config import Config
from social_autopilot.llm import LLMProvider
from social_autopilot.packs import ContentPack, build_pack
from social_autopilot.publish import PublishOutcome, publish_approved
from social_autopilot.publishers.base import Publisher
from social_autopilot.publishers.factory import get_publisher
from social_autopilot.queue import Draft, DraftQueue
from social_autopilot.rewriter import Idea, rewrite_idea
from social_autopilot.utils import read_json, write_json

STEPS = ("calendar", "drafts", "publish", "analytics")


class PipelineError(RuntimeError):
    pass


@dataclass
class PipelineResult:
    entries: int = 0
    drafts_added: int = 0
    resumed_entries: int = 0
    skipped_steps: list[str] = field(default_factory=list)
    publish: list[PublishOutcome] = field(default_factory=list)
    analytics_path: Path | None = None
    queue_counts: dict[str, int] = field(default_factory=dict)
    restarted: bool = False


def config_fingerprint(config: Config) -> str:
    data = {
        "brand": config.brand.__dict__,
        "goal": config.goal,
        "pillars": [p.__dict__ for p in config.pillars],
        "calendar": {**config.calendar.__dict__, "start": config.calendar.start.isoformat()},
        "platforms": config.platforms,
    }
    blob = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def state_paths(state_dir: Path) -> dict[str, Path]:
    return {
        "state": state_dir / "pipeline.json",
        "calendar": state_dir / "calendar.json",
        "calendar_md": state_dir / "calendar.md",
        "packs": state_dir / "packs",
        "queue": state_dir / "queue.json",
        "analytics": state_dir / "analytics.md",
    }


def drafts_for_entry(
    config: Config, entry: CalendarEntry, llm: LLMProvider | None
) -> tuple[ContentPack, list[Draft]]:
    brand = config.brand
    pack = build_pack(
        brand, entry.topic, angle=entry.angle, pillar=entry.pillar, goal=config.goal, llm=llm
    )
    idea = Idea(topic=entry.topic, angle=entry.angle, pillar=entry.pillar, format=entry.format)
    variants = rewrite_idea(brand, idea, config.platforms, goal=config.goal, llm=llm, pack=pack)
    drafts = [
        Draft(
            id="",
            entry_id=entry.id,
            platform=v.platform,
            text=v.text,
            hashtags=v.hashtags,
            topic=entry.topic,
            pillar=entry.pillar,
            scheduled_date=entry.date,
            scheduled_time=entry.time,
            timezone=entry.timezone,
            source=v.source,
            warnings=v.warnings,
        )
        for v in variants
    ]
    return pack, drafts


def run_pipeline(
    config: Config,
    *,
    llm: LLMProvider | None = None,
    live: bool = False,
    restart: bool = False,
    stop_after: str | None = None,
    ignore_schedule: bool = False,
    now: dt.datetime | None = None,
    publisher_factory: Callable[[str], Publisher] = get_publisher,
    on_progress: Callable[[str], None] | None = None,
) -> PipelineResult:
    if stop_after and stop_after not in STEPS:
        raise PipelineError(f"unknown step '{stop_after}', use one of {', '.join(STEPS)}")
    say = on_progress or (lambda _msg: None)
    paths = state_paths(config.state_dir)
    fingerprint = config_fingerprint(config)
    state = read_json(paths["state"], default=None)
    if state and state.get("fingerprint") != fingerprint and not restart:
        raise PipelineError(
            "config changed since the last run. Re-run with --restart to build a new plan "
            "(unapproved drafts from the old plan are dropped; approved and published "
            "ones are kept)."
        )
    if not state or restart:
        state = {"fingerprint": fingerprint, "done": [], "entries_done": []}
        write_json(paths["state"], state)

    def mark(step: str) -> None:
        if step not in state["done"]:
            state["done"].append(step)
        write_json(paths["state"], state)

    result = PipelineResult()
    result.restarted = restart

    # 1. Calendar
    if "calendar" in state["done"] and paths["calendar"].exists():
        result.skipped_steps.append("calendar")
        entries = [CalendarEntry.from_dict(e) for e in read_json(paths["calendar"])]
        say(f"calendar: reusing {len(entries)} entries")
    else:
        entries = build_calendar(config, llm=llm)
        write_json(paths["calendar"], [e.to_dict() for e in entries])
        paths["calendar_md"].write_text(
            calendar_markdown(entries, f"{config.brand.name} content calendar"), encoding="utf-8"
        )
        mark("calendar")
        say(f"calendar: {len(entries)} entries written to {paths['calendar_md']}")
    result.entries = len(entries)
    if stop_after == "calendar":
        return result

    # 2. Drafts, one entry at a time so an interruption loses at most one entry
    queue = DraftQueue(paths["queue"])
    if restart:
        pruned = queue.prune_drafts({e.id for e in entries})
        if pruned:
            queue.save()
            say(f"drafts: dropped {pruned} unapproved drafts from the previous plan")
    if "drafts" in state["done"]:
        result.skipped_steps.append("drafts")
        say("drafts: already generated")
    else:
        done = set(state["entries_done"])
        result.resumed_entries = len(done)
        for entry in entries:
            if entry.id in done:
                continue
            pack, drafts = drafts_for_entry(config, entry, llm)
            write_json(paths["packs"] / f"{entry.id}.json", pack.to_dict())
            for draft in drafts:
                _, added = queue.add(draft)
                result.drafts_added += int(added)
            queue.save()
            state["entries_done"].append(entry.id)
            write_json(paths["state"], state)
        mark("drafts")
        say(f"drafts: {result.drafts_added} new drafts queued in {paths['queue']}")
    result.queue_counts = queue.counts()
    if stop_after == "drafts":
        return result

    # 3. Publish: always re-evaluated, since approvals happen between runs
    result.publish = publish_approved(
        queue,
        live=live,
        ignore_schedule=ignore_schedule,
        now=now,
        publisher_factory=publisher_factory,
    )
    result.queue_counts = queue.counts()
    mode = "live" if live else "dry run"
    say(f"publish ({mode}): {len(result.publish)} approved drafts considered")
    if stop_after == "publish":
        return result

    # 4. Analytics
    if config.analytics_csv and config.analytics_csv.exists():
        report = analyze(config.analytics_csv, llm=llm)
        paths["analytics"].write_text(report_markdown(report), encoding="utf-8")
        result.analytics_path = paths["analytics"]
        mark("analytics")
        say(f"analytics: report written to {paths['analytics']}")
    return result
