import datetime as dt

import pytest

from social_autopilot.config import ConfigError, load_config, next_monday, parse_config


def test_example_config_parses(raw_config, tmp_path):
    cfg = parse_config(raw_config, base_dir=tmp_path)
    assert cfg.brand.name == "Ledgerline"
    assert cfg.calendar.start == dt.date(2026, 12, 7)
    assert cfg.calendar.timezone == "Asia/Karachi"
    assert cfg.platforms == ["linkedin", "x", "instagram", "facebook", "threads", "bluesky"]
    assert len(cfg.pillars) == 3
    assert cfg.state_dir == tmp_path / ".social-autopilot"


def test_minimal_config_uses_defaults(tmp_path):
    cfg = parse_config({"brand": {"name": "A", "niche": "b"}}, base_dir=tmp_path)
    assert len(cfg.pillars) == 4
    assert cfg.calendar.days == ["mon", "wed", "fri"]
    assert cfg.calendar.posts_per_week == 3
    assert len(cfg.platforms) == 6
    assert "A" in cfg.goal
    assert cfg.calendar.start.weekday() == 0


@pytest.mark.parametrize(
    "raw,msg",
    [
        ({}, "brand"),
        ({"brand": {"name": "A"}}, "brand.niche"),
        ({"brand": {"name": "A", "niche": "b"}, "calendar": {"days": ["funday"]}}, "weekday"),
        ({"brand": {"name": "A", "niche": "b"}, "calendar": {"weeks": 0}}, "weeks"),
        ({"brand": {"name": "A", "niche": "b"}, "calendar": {"start": "soon"}}, "YYYY-MM-DD"),
        ({"brand": {"name": "A", "niche": "b"}, "calendar": {"time": "9am"}}, "HH:MM"),
        ({"brand": {"name": "A", "niche": "b"}, "platforms": ["myspace"]}, "unknown platform"),
        ({"brand": {"name": "A", "niche": "b"}, "pillars": [{"description": "x"}]}, "name"),
    ],
)
def test_invalid_configs(raw, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_config(raw)


def test_platform_aliases_and_dedupe():
    cfg = parse_config(
        {"brand": {"name": "A", "niche": "b"}, "platforms": ["Twitter", "x", "LinkedIn"]}
    )
    assert cfg.platforms == ["x", "linkedin"]


def test_audience_short_strips_qualifiers(raw_config):
    cfg = parse_config(raw_config)
    assert cfg.brand.audience_short == "agency owners"
    assert cfg.brand.topic_short == "cash flow"


def test_load_config_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_load_config_bad_yaml(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("brand: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(path)


def test_load_config_relative_state_dir(config_file):
    cfg = load_config(config_file)
    assert cfg.state_dir == config_file.parent / ".social-autopilot"
    assert cfg.analytics_csv == config_file.parent / "engagement.csv"


def test_next_monday():
    assert next_monday(dt.date(2026, 12, 2)) == dt.date(2026, 12, 7)
    assert next_monday(dt.date(2026, 12, 7)) == dt.date(2026, 12, 14)
