import json

import pytest

from social_autopilot.utils import (
    extract_json,
    read_json,
    short_id,
    slugify,
    stable_choice,
    stable_hash,
    strip_dashes,
    write_json,
)


def test_slugify_basic():
    assert slugify("Hello, World! 2026") == "hello-world-2026"


def test_slugify_empty_falls_back():
    assert slugify("!!!") == "item"


def test_stable_hash_is_deterministic():
    assert stable_hash("a", "b") == stable_hash("a", "b")
    assert stable_hash("a", "b") != stable_hash("b", "a")


def test_stable_choice_deterministic_and_validates():
    opts = ["x", "y", "z"]
    assert stable_choice(opts, "seed") == stable_choice(opts, "seed")
    with pytest.raises(ValueError):
        stable_choice([], "seed")


def test_short_id_length():
    assert len(short_id("a", "b")) == 8


def test_write_and_read_json_roundtrip(tmp_path):
    path = tmp_path / "nested" / "data.json"
    write_json(path, {"a": [1, 2]})
    assert read_json(path) == {"a": [1, 2]}
    assert not list(path.parent.glob("*.tmp"))


def test_read_json_default(tmp_path):
    assert read_json(tmp_path / "missing.json", default={"x": 1}) == {"x": 1}


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Sure, here it is: {"a": 1} hope that helps', {"a": 1}),
        ("[1, 2]", [1, 2]),
        ("no json here", None),
        ("", None),
    ],
)
def test_extract_json(text, expected):
    assert extract_json(text) == expected


def test_strip_dashes():
    assert strip_dashes("one \u2014 two") == "one, two"
    assert strip_dashes("pages 3\u20135") == "pages 3-5"
    assert "\u2013" not in strip_dashes("a \u2013 b")


def test_write_json_is_valid_json(tmp_path):
    path = tmp_path / "x.json"
    write_json(path, {"k": "v\u00e9"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"k": "v\u00e9"}
