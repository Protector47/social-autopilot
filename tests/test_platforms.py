import pytest

from social_autopilot.platforms import PLATFORMS, get_rules, normalize_platforms


def test_all_six_platforms_defined():
    assert set(PLATFORMS) == {"linkedin", "x", "instagram", "facebook", "threads", "bluesky"}


def test_limits():
    assert get_rules("x").max_chars == 280
    assert get_rules("bluesky").max_chars == 300
    assert get_rules("threads").max_chars == 500
    assert get_rules("instagram").max_hashtags == 5
    assert get_rules("threads").max_hashtags == 1


def test_only_x_and_linkedin_publishable():
    assert {p for p, r in PLATFORMS.items() if r.publishable} == {"x", "linkedin"}


def test_aliases():
    assert get_rules("Twitter").name == "x"
    assert get_rules(" LINKEDIN ").name == "linkedin"


def test_unknown():
    with pytest.raises(KeyError):
        get_rules("orkut")


def test_normalize_defaults_to_all():
    assert normalize_platforms(None) == list(PLATFORMS)
    assert normalize_platforms(["x", "twitter"]) == ["x"]


def test_describe_mentions_limits():
    assert "280" in get_rules("x").describe()
