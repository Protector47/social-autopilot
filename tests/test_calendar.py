import datetime as dt

from conftest import FakeLLM
from social_autopilot.calendar import (
    FORMATS,
    build_calendar,
    calendar_markdown,
    offline_ideas,
    schedule_slots,
)
from social_autopilot.config import parse_config


def test_slots_count_and_days(config):
    slots = schedule_slots(config)
    assert len(slots) == config.calendar.weeks * config.calendar.posts_per_week
    assert {d.weekday() for _, d, _ in slots} == {0, 2, 4}
    assert all(t == "09:30" for _, _, t in slots)


def test_slots_never_before_start(raw_config):
    raw_config["calendar"]["start"] = "2026-12-09"  # a Wednesday
    cfg = parse_config(raw_config)
    slots = schedule_slots(cfg)
    assert min(d for _, d, _ in slots) == dt.date(2026, 12, 9)
    assert len(slots) == 6


def test_extra_posts_get_later_time(raw_config):
    raw_config["calendar"].update({"days": ["tue"], "posts_per_week": 2, "weeks": 1})
    slots = schedule_slots(parse_config(raw_config))
    assert [t for _, _, t in slots] == ["09:30", "12:30"]
    assert slots[0][1] == slots[1][1]


def test_offline_ideas_unique_and_deterministic(config):
    ideas = offline_ideas(config, 40)
    assert len(ideas) == 40
    assert len({t.lower() for t, _, _ in ideas}) == 40
    assert ideas == offline_ideas(config, 40)
    assert all(f in FORMATS for _, _, f in ideas)


def test_build_calendar_offline(config):
    entries = build_calendar(config)
    assert len(entries) == 6
    assert [e.pillar for e in entries[:3]] == ["Money mistakes", "How to", "Numbers"]
    assert len({e.id for e in entries}) == 6
    assert entries == build_calendar(config)
    assert entries[0].timezone == "Asia/Karachi"


def test_build_calendar_with_llm(config):
    items = [
        {"topic": f"Idea {i} \u2014 detail", "angle": "because", "format": "carousel"}
        for i in range(6)
    ]
    entries = build_calendar(config, llm=FakeLLM([items]))
    assert entries[0].topic == "Idea 0, detail"
    assert entries[0].format == "carousel"


def test_llm_wrong_length_falls_back(config):
    entries = build_calendar(config, llm=FakeLLM([[{"topic": "only one"}]]))
    assert entries[0].topic != "only one"


def test_llm_bad_format_value_is_coerced(config):
    items = [{"topic": f"T{i}", "format": "hologram"} for i in range(6)]
    entries = build_calendar(config, llm=FakeLLM([items]))
    assert all(e.format == "text" for e in entries)


def test_calendar_markdown(config):
    md = calendar_markdown(build_calendar(config), "Plan")
    assert md.startswith("# Plan")
    assert md.count("\n| 2026-") == 6


def test_entry_roundtrip(config):
    from social_autopilot.calendar import CalendarEntry

    entry = build_calendar(config)[0]
    assert CalendarEntry.from_dict(entry.to_dict()) == entry
