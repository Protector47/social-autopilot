import pytest

from conftest import FakeLLM
from social_autopilot.analytics import (
    AnalyticsError,
    analyze,
    load_rows,
    report_markdown,
    rule_suggestions,
)


def write(tmp_path, text, name="e.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_example_csv_loads(engagement_csv):
    rows = load_rows(engagement_csv)
    assert len(rows) == 108
    assert {r.platform for r in rows} == {
        "linkedin",
        "x",
        "instagram",
        "threads",
        "bluesky",
        "facebook",
    }
    assert all(r.posted is not None for r in rows)


def test_example_report_findings(engagement_csv):
    report = analyze(engagement_csv)
    assert report.by_platform[0].key == "linkedin"
    assert report.by_platform[-1].key == "x"
    assert report.by_pillar[0].key == "Money mistakes"
    assert report.by_format[0].key == "carousel"
    assert report.suggestion_source == "rules"
    assert any("linkedin" in s for s in report.suggestions)
    assert 0 < report.overall_rate < 1


def test_aliases_and_bom(tmp_path):
    csv_text = (
        "\ufeffNetwork,Views,Reactions,Replies,Reposts,Published\n"
        "Twitter,1000,10,5,5,2026-11-02T09:00:00Z\n"
        'LinkedIn,"2,000",80,10,10,2026-11-03 13:00\n'
    )
    rows = load_rows(write(tmp_path, csv_text))
    assert [r.platform for r in rows] == ["x", "linkedin"]
    assert rows[0].engagements == 20 and rows[1].impressions == 2000
    assert rows[0].posted.hour == 9


def test_missing_required_columns(tmp_path):
    with pytest.raises(AnalyticsError, match="impressions"):
        load_rows(write(tmp_path, "platform,likes\nx,1\n"))


def test_missing_file(tmp_path):
    with pytest.raises(AnalyticsError, match="not found"):
        load_rows(tmp_path / "nope.csv")


def test_empty_rows(tmp_path):
    with pytest.raises(AnalyticsError, match="no usable rows"):
        load_rows(write(tmp_path, "platform,impressions\n,100\n"))


def test_bad_numbers_count_as_zero(tmp_path):
    rows = load_rows(write(tmp_path, "platform,impressions,likes\nx,abc,n/a\n"))
    assert rows[0].impressions == 0 and rows[0].engagements == 0 and rows[0].rate == 0


def test_date_only_has_no_hour_bucket(tmp_path):
    text = "platform,impressions,likes,date\nx,100,5,2026-11-02\nx,100,5,2026-11-03\n"
    report = analyze(write(tmp_path, text))
    assert report.by_hour == []
    assert [s.key for s in report.by_weekday] == ["Mon", "Tue"]


def test_small_data_gives_safe_suggestion(tmp_path):
    report = analyze(write(tmp_path, "platform,impressions,likes\nx,0,0\n"))
    assert report.suggestions == [
        "Not enough data yet. Post at least two items per platform and rerun."
    ]


def test_rule_suggestions_need_two_posts_per_group(tmp_path):
    text = "platform,impressions,likes\nx,100,50\nlinkedin,100,1\nlinkedin,100,2\n"
    report = analyze(write(tmp_path, text))
    assert not any(s.startswith("Lean into") for s in rule_suggestions(report))


def test_llm_suggestions_prepended(engagement_csv):
    llm = FakeLLM([["Post a carousel on LinkedIn about late invoices \u2014 it wins."]])
    report = analyze(engagement_csv, llm=llm)
    assert report.suggestions[0] == "Post a carousel on LinkedIn about late invoices, it wins."
    assert report.suggestion_source == "fake+rules"
    assert '"by_platform"' in llm.prompts[0]


def test_llm_garbage_keeps_rules(engagement_csv):
    report = analyze(engagement_csv, llm=FakeLLM(["{}"]))
    assert report.suggestion_source == "rules"


def test_markdown_and_dict(engagement_csv):
    report = analyze(engagement_csv, top_n=3)
    md = report_markdown(report)
    assert md.startswith("# Engagement summary")
    assert "## By platform" in md and "## Next post suggestions (rules)" in md
    data = report.to_dict()
    assert len(data["top_posts"]) == 3
    assert data["total_posts"] == 108
