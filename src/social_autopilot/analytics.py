"""Engagement summary from an exported CSV, with next post suggestions.

The CSV format is loose on purpose: native exports from LinkedIn, X, Meta, or
a scheduler use different column names, so common aliases are accepted. Only
a platform column and an impressions (or reach) column are required.
"""

from __future__ import annotations

import csv
import datetime as dt
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from social_autopilot.llm import LLMProvider, safe_complete
from social_autopilot.utils import extract_json, strip_dashes

ALIASES = {
    "platform": ("platform", "network", "channel", "social network"),
    "impressions": ("impressions", "views", "reach", "impression count"),
    "likes": ("likes", "reactions", "favorites", "like count"),
    "comments": ("comments", "replies", "comment count"),
    "shares": ("shares", "reposts", "retweets", "share count"),
    "saves": ("saves", "bookmarks", "saved"),
    "clicks": ("clicks", "link clicks", "url clicks"),
    "date": ("date", "published_at", "published", "posted_at", "created_at", "time"),
    "topic": ("topic", "text", "post", "content", "title", "message"),
    "pillar": ("pillar", "category", "theme"),
    "format": ("format", "type", "media type", "post type"),
    "post_id": ("post_id", "id", "post id", "url"),
}
ENGAGEMENT_FIELDS = ("likes", "comments", "shares", "saves", "clicks")
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MIN_GROUP = 2


class AnalyticsError(ValueError):
    pass


@dataclass
class PostRow:
    platform: str
    impressions: int
    engagements: int
    topic: str = ""
    pillar: str = ""
    format: str = ""
    posted: dt.datetime | None = None
    post_id: str = ""

    @property
    def rate(self) -> float:
        return self.engagements / self.impressions if self.impressions else 0.0


@dataclass
class GroupStat:
    key: str
    posts: int
    impressions: int
    engagements: int

    @property
    def rate(self) -> float:
        return self.engagements / self.impressions if self.impressions else 0.0


@dataclass
class AnalyticsReport:
    total_posts: int
    total_impressions: int
    total_engagements: int
    by_platform: list[GroupStat]
    by_pillar: list[GroupStat]
    by_format: list[GroupStat]
    by_weekday: list[GroupStat]
    by_hour: list[GroupStat]
    top_posts: list[PostRow]
    suggestions: list[str] = field(default_factory=list)
    suggestion_source: str = "rules"

    @property
    def overall_rate(self) -> float:
        return self.total_engagements / self.total_impressions if self.total_impressions else 0.0

    def to_dict(self) -> dict:
        def stats(items: list[GroupStat]) -> list[dict]:
            return [{**asdict(s), "rate": round(s.rate, 4)} for s in items]

        return {
            "total_posts": self.total_posts,
            "total_impressions": self.total_impressions,
            "total_engagements": self.total_engagements,
            "overall_rate": round(self.overall_rate, 4),
            "by_platform": stats(self.by_platform),
            "by_pillar": stats(self.by_pillar),
            "by_format": stats(self.by_format),
            "by_weekday": stats(self.by_weekday),
            "by_hour": stats(self.by_hour),
            "top_posts": [
                {
                    "platform": p.platform,
                    "topic": p.topic,
                    "pillar": p.pillar,
                    "rate": round(p.rate, 4),
                    "impressions": p.impressions,
                }
                for p in self.top_posts
            ],
            "suggestions": self.suggestions,
            "suggestion_source": self.suggestion_source,
        }


def _to_int(value: str | None) -> int:
    if value is None:
        return 0
    text = str(value).strip().replace(",", "")
    if not text:
        return 0
    try:
        return max(int(float(text)), 0)
    except ValueError:
        return 0


def _parse_dt(value: str) -> dt.datetime | None:
    text = (value or "").strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in ("%m/%d/%Y %H:%M", "%m/%d/%Y", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _column_map(headers: list[str]) -> dict[str, str]:
    lowered = {h.strip().lower(): h for h in headers if h}
    mapping: dict[str, str] = {}
    for field_name, names in ALIASES.items():
        for name in names:
            if name in lowered:
                mapping[field_name] = lowered[name]
                break
    return mapping


def load_rows(path: str | Path) -> list[PostRow]:
    path = Path(path)
    if not path.exists():
        raise AnalyticsError(f"CSV not found: {path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        cols = _column_map(reader.fieldnames or [])
        missing = [f for f in ("platform", "impressions") if f not in cols]
        if missing:
            raise AnalyticsError(
                f"CSV needs columns for {', '.join(missing)}; found {reader.fieldnames}"
            )
        rows = []
        for raw in reader:
            platform = (raw.get(cols["platform"]) or "").strip().lower()
            if not platform:
                continue
            if platform == "twitter":
                platform = "x"
            engagements = sum(_to_int(raw.get(cols[f])) for f in ENGAGEMENT_FIELDS if f in cols)
            rows.append(
                PostRow(
                    platform=platform,
                    impressions=_to_int(raw.get(cols["impressions"])),
                    engagements=engagements,
                    topic=(raw.get(cols["topic"]) or "").strip() if "topic" in cols else "",
                    pillar=(raw.get(cols["pillar"]) or "").strip() if "pillar" in cols else "",
                    format=(raw.get(cols["format"]) or "").strip().lower()
                    if "format" in cols
                    else "",
                    posted=_parse_dt(raw.get(cols["date"]) or "") if "date" in cols else None,
                    post_id=(raw.get(cols["post_id"]) or "").strip() if "post_id" in cols else "",
                )
            )
    if not rows:
        raise AnalyticsError(f"no usable rows in {path}")
    return rows


def _hour_key(row: PostRow) -> str:
    # A bare date parses as midnight; treat that as "no time given".
    if row.posted is None or (row.posted.hour == 0 and row.posted.minute == 0):
        return ""
    return f"{row.posted.hour:02d}"


def _group(rows: list[PostRow], key_fn) -> list[GroupStat]:
    buckets: dict[str, list[PostRow]] = defaultdict(list)
    for row in rows:
        key = key_fn(row)
        if key:
            buckets[key].append(row)
    stats = [
        GroupStat(
            key=k,
            posts=len(v),
            impressions=sum(r.impressions for r in v),
            engagements=sum(r.engagements for r in v),
        )
        for k, v in buckets.items()
    ]
    return sorted(stats, key=lambda s: (-s.rate, -s.posts, s.key))


def _reliable(stats: list[GroupStat]) -> list[GroupStat]:
    return [s for s in stats if s.posts >= MIN_GROUP and s.impressions > 0]


def rule_suggestions(report: AnalyticsReport) -> list[str]:
    tips: list[str] = []
    overall = report.overall_rate
    platforms = _reliable(report.by_platform)
    if len(platforms) >= 2:
        best, worst = platforms[0], platforms[-1]
        tips.append(
            f"Lean into {best.key}: {best.rate:.1%} engagement vs {overall:.1%} overall. "
            f"Rework or post less on {worst.key} ({worst.rate:.1%})."
        )
    pillars = _reliable(report.by_pillar)
    if pillars:
        tips.append(
            f"'{pillars[0].key}' is the strongest pillar ({pillars[0].rate:.1%}). "
            "Give it at least one extra slot next week."
        )
        if len(pillars) > 1 and pillars[-1].rate < overall * 0.6:
            tips.append(
                f"'{pillars[-1].key}' trails at {pillars[-1].rate:.1%}. Test a sharper hook "
                "or a different format before dropping it."
            )
    formats = _reliable(report.by_format)
    if formats:
        tips.append(f"Best format so far: {formats[0].key} ({formats[0].rate:.1%}).")
    days, hours = _reliable(report.by_weekday), _reliable(report.by_hour)
    if days:
        slot = days[0].key + (f" around {hours[0].key}:00" if hours else "")
        tips.append(f"Schedule the next important post on {slot}.")
    if report.top_posts:
        top = report.top_posts[0]
        label = top.topic[:80] or top.post_id or "your top post"
        tips.append(
            f'Write a follow up to "{label}" on {top.platform} ({top.rate:.1%}): '
            "same topic, new angle or a deeper how to."
        )
    if not tips:
        tips.append("Not enough data yet. Post at least two items per platform and rerun.")
    return tips


def _llm_suggestions(report: AnalyticsReport, llm: LLMProvider) -> list[str] | None:
    import json

    summary = json.dumps(
        {k: v for k, v in report.to_dict().items() if k != "suggestions"}, indent=1
    )
    prompt = (
        "Here is an engagement summary for a social media account:\n"
        f"{summary}\n\nSuggest the next 3 posts. For each give the platform, topic, format, "
        "and why the data supports it, in one sentence. Return only a JSON array of 3 "
        "strings. No em dashes."
    )
    data = extract_json(safe_complete(llm, prompt, system="You are a social media analyst."))
    if isinstance(data, list) and data and all(isinstance(x, str) for x in data):
        return [strip_dashes(x.strip()) for x in data if x.strip()][:5]
    return None


def analyze(path: str | Path, *, llm: LLMProvider | None = None, top_n: int = 5) -> AnalyticsReport:
    rows = load_rows(path)
    report = AnalyticsReport(
        total_posts=len(rows),
        total_impressions=sum(r.impressions for r in rows),
        total_engagements=sum(r.engagements for r in rows),
        by_platform=_group(rows, lambda r: r.platform),
        by_pillar=_group(rows, lambda r: r.pillar),
        by_format=_group(rows, lambda r: r.format),
        by_weekday=_group(rows, lambda r: WEEKDAY_NAMES[r.posted.weekday()] if r.posted else ""),
        by_hour=_group(rows, _hour_key),
        top_posts=sorted(
            (r for r in rows if r.impressions > 0), key=lambda r: (-r.rate, -r.impressions)
        )[:top_n],
    )
    report.suggestions = rule_suggestions(report)
    if llm is not None and not llm.is_offline:
        extra = _llm_suggestions(report, llm)
        if extra:
            report.suggestions = extra + report.suggestions
            report.suggestion_source = f"{llm.name}+rules"
    return report


def report_markdown(report: AnalyticsReport) -> str:
    lines = [
        "# Engagement summary",
        "",
        f"- Posts: {report.total_posts}",
        f"- Impressions: {report.total_impressions:,}",
        f"- Engagements: {report.total_engagements:,}",
        f"- Engagement rate: {report.overall_rate:.2%}",
        "",
    ]

    def table(title: str, stats: list[GroupStat]) -> None:
        if not stats:
            return
        lines.extend(
            [
                f"## By {title}",
                "",
                "| Key | Posts | Impressions | Rate |",
                "| --- | --- | --- | --- |",
            ]
        )
        for s in stats:
            lines.append(f"| {s.key} | {s.posts} | {s.impressions:,} | {s.rate:.2%} |")
        lines.append("")

    table("platform", report.by_platform)
    table("pillar", report.by_pillar)
    table("format", report.by_format)
    table("weekday", report.by_weekday)
    table("hour", report.by_hour)
    if report.top_posts:
        lines.extend(["## Top posts", ""])
        for i, p in enumerate(report.top_posts, start=1):
            label = (p.topic or p.post_id or "untitled").replace("\n", " ")[:90]
            lines.append(f"{i}. {p.platform}: {label} ({p.rate:.2%})")
        lines.append("")
    lines.extend([f"## Next post suggestions ({report.suggestion_source})", ""])
    lines.extend(f"- {tip}" for tip in report.suggestions)
    return "\n".join(lines) + "\n"
