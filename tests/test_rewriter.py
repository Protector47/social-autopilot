import json

import pytest

from conftest import FakeLLM
from social_autopilot.packs import ContentPack
from social_autopilot.platforms import get_rules
from social_autopilot.rewriter import (
    Idea,
    fit,
    llm_text_to_variant,
    measure,
    rewrite_idea,
    split_hashtags,
)

ALL = ["linkedin", "x", "instagram", "facebook", "threads", "bluesky"]


def test_measure_weights_urls_on_x_only():
    text = "see https://example.com/a/very/long/path/that/goes/on/and/on"
    assert measure(get_rules("x"), text) == len("see ") + 23
    assert measure(get_rules("linkedin"), text) == len(text)


def test_split_hashtags():
    clean, tags = split_hashtags("Ship it #DevOps today\n\n#CI #CD")
    assert tags == ["#DevOps", "#CI", "#CD"]
    assert "#" not in clean
    assert clean.startswith("Ship it")


def test_split_hashtags_ignores_html_entities_and_anchors():
    _, tags = split_hashtags("Use &#39; and a#b")
    assert tags == []


def test_fit_caps_hashtags():
    text, tags, warnings = fit(get_rules("threads"), ["Hook", "Body."], ["a1", "b2", "c3"])
    assert tags == ["#A1"]
    assert any("capped" in w for w in warnings)
    assert text.endswith("#A1")


def test_fit_drops_middle_sentences_and_keeps_hook_and_cta():
    rules = get_rules("x")
    parts = [
        "HOOK line.",
        *[f"Body sentence number {i} with padding words." for i in range(10)],
        "CTA.",
    ]
    text, _, warnings = fit(rules, parts, ["one"])
    assert measure(rules, text) <= 280
    assert text.startswith("HOOK line.")
    assert "CTA." in text
    assert any("dropped" in w for w in warnings)


def test_fit_hard_truncates_giant_hook():
    rules = get_rules("bluesky")
    text, _, warnings = fit(rules, ["word " * 200], [])
    assert len(text) <= 300
    assert text.endswith("...")
    assert any("truncated" in w for w in warnings)


def test_fit_strips_dashes():
    text, _, _ = fit(get_rules("linkedin"), ["A \u2014 B"], [])
    assert "\u2014" not in text


def test_fit_warns_about_links_on_instagram():
    _, _, warnings = fit(get_rules("instagram"), ["Hook", "https://x.y"], [])
    assert any("link in bio" in w for w in warnings)


@pytest.mark.parametrize("platform", ALL)
def test_offline_variants_respect_rules(config, platform):
    idea = Idea(topic="Why agencies run out of cash in profitable months", angle="late invoices")
    (variant,) = rewrite_idea(config.brand, idea, [platform], goal=config.goal)
    rules = get_rules(platform)
    assert variant.char_count <= rules.max_chars
    assert len(variant.hashtags) <= rules.max_hashtags
    assert variant.text.count("#") <= rules.max_hashtags
    assert variant.source == "offline"
    assert "\u2014" not in variant.text and "\u2013" not in variant.text


def test_offline_variants_are_deterministic(config):
    idea = Idea(topic="Close the books in one afternoon")
    a = rewrite_idea(config.brand, idea, ALL)
    b = rewrite_idea(config.brand, idea, ALL)
    assert [v.text for v in a] == [v.text for v in b]


def test_variants_differ_across_platforms(config):
    idea = Idea(topic="Close the books in one afternoon", angle="weekly ritual")
    texts = [v.text for v in rewrite_idea(config.brand, idea, ALL)]
    assert len(set(texts)) == len(texts)


def test_instagram_uses_link_in_bio(config):
    (v,) = rewrite_idea(
        config.brand, Idea(topic="Pricing retainers"), ["instagram"], goal="signups"
    )
    assert "http" not in v.text
    assert "bio" in v.text.lower()


def test_topic_not_repeated_in_body(config):
    idea = Idea(topic="The cost of ignoring cash flow")
    (v,) = rewrite_idea(config.brand, idea, ["linkedin"])
    assert v.text.count("The cost of ignoring cash flow") == 1


def test_llm_variants_are_fitted(config):
    long_x = "Great hook. " + "More words here. " * 40 + "#One #Two #Three #Four"
    response = json.dumps({"linkedin": "LI hook\n\nBody\n\n#A #B #C #D #E", "twitter": long_x})
    llm = FakeLLM(router=lambda p: response if "one post per platform" in p else "")
    variants = rewrite_idea(config.brand, Idea(topic="t"), ["linkedin", "x", "threads"], llm=llm)
    li, x, th = variants
    assert li.source == "fake" and li.hashtags == ["#A", "#B", "#C"]
    assert x.source == "fake" and x.char_count <= 280 and x.text.startswith("Great hook.")
    assert th.source == "offline"  # missing from the model response


def test_llm_text_to_variant_uses_pack_tags_when_none():
    pack = ContentPack(topic="t", hashtags=["#Pack"])
    v = llm_text_to_variant("x", "Plain text with no tags.", pack, "fake")
    assert v.hashtags == ["#Pack"]


def test_offline_variants_do_not_warn_about_expected_cap(config):
    (v,) = rewrite_idea(config.brand, Idea(topic="Close the books"), ["threads"])
    assert not any("capped" in w for w in v.warnings)


def test_llm_overtagging_is_reported():
    pack = ContentPack(topic="t", hashtags=["#Pack"])
    v = llm_text_to_variant("threads", "Text #A #B #C", pack, "fake")
    assert v.hashtags == ["#A"]
    assert any("capped" in w for w in v.warnings)
