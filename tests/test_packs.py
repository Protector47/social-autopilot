import pytest

from conftest import FakeLLM
from social_autopilot.packs import (
    build_pack,
    keywords_from_text,
    normalize_hashtags,
    offline_ctas,
    offline_hooks,
    seo_hashtags,
    to_hashtag,
)


@pytest.mark.parametrize(
    "phrase,tag",
    [
        ("cash flow", "#CashFlow"),
        ("#CashFlow", "#CashFlow"),
        ("AI tools", "#AITools"),
        ("b2b saas", "#B2bSaas"),
        ("2026", ""),
        ("!!!", ""),
        ("x" * 40, ""),
    ],
)
def test_to_hashtag(phrase, tag):
    assert to_hashtag(phrase) == tag


def test_to_hashtag_is_idempotent():
    assert to_hashtag(to_hashtag("profit margin")) == "#ProfitMargin"


def test_normalize_hashtags_dedupes_case_insensitive():
    assert normalize_hashtags(["cash flow", "#cashFlow", "CashFlow", "tax"]) == [
        "#CashFlow",
        "#Tax",
    ]
    assert normalize_hashtags(["a1", "b2", "c3"], limit=2) == ["#A1", "#B2"]


def test_keywords_from_text_skips_stopwords():
    assert keywords_from_text("How to fix your cash flow with invoices") == [
        "cash",
        "flow",
        "invoices",
    ]


def test_seo_hashtags_puts_matching_keywords_first(config):
    tags = seo_hashtags(config.brand, "Chasing late invoicing without awkward emails")
    assert tags[0] == "#Invoicing"
    assert len(tags) <= 10
    assert len({t.lower() for t in tags}) == len(tags)


def test_offline_hooks_cover_styles_and_are_deterministic(config):
    hooks = offline_hooks(config.brand, "The cost of ignoring cash flow")
    assert len(hooks) == 5
    assert hooks == offline_hooks(config.brand, "The cost of ignoring cash flow")
    assert all(h.startswith("The cost of ignoring cash flow") for h in hooks)


def test_question_topic_becomes_question_hook(config):
    hooks = offline_hooks(config.brand, "why agencies run out of cash")
    assert hooks[0] == "Why agencies run out of cash?"


def test_ctas_lead_with_link_for_signup_goal(config):
    ctas = offline_ctas(config.brand, "topic", goal=config.goal)
    assert "https://example.com/newsletter" in ctas[0]


def test_ctas_without_url_have_no_link(config):
    config.brand.cta_url = ""
    assert all("http" not in c for c in offline_ctas(config.brand, "topic", goal="signups"))


def test_offline_pack(config):
    pack = build_pack(config.brand, "Close the books in one afternoon", angle="a weekly ritual")
    assert pack.source == "offline"
    assert len(pack.hooks) == 5 and len(pack.captions) == 2 and pack.ctas and pack.hashtags
    assert "a weekly ritual" in pack.captions[0]


def test_llm_pack_is_used_and_sanitized(config):
    llm = FakeLLM(
        [
            {
                "hooks": ["Hook one \u2014 sharp", "Hook two"],
                "captions": ["Cap"],
                "ctas": ["Reply below"],
                "hashtags": ["cash flow", "#CashFlow", "agency ops"],
            }
        ]
    )
    pack = build_pack(config.brand, "topic", llm=llm)
    assert pack.source == "fake"
    assert pack.hooks[0] == "Hook one, sharp"
    assert pack.hashtags == ["#CashFlow", "#AgencyOps"]
    assert "topic" in llm.prompts[0]


def test_llm_garbage_falls_back_to_offline(config):
    pack = build_pack(config.brand, "topic", llm=FakeLLM(["not json at all"]))
    assert pack.source == "offline"


def test_llm_partial_fields_fill_from_offline(config):
    pack = build_pack(config.brand, "topic", llm=FakeLLM([{"hooks": ["Only hooks"]}]))
    assert pack.hooks == ["Only hooks"]
    assert len(pack.captions) == 2
    assert pack.hashtags
