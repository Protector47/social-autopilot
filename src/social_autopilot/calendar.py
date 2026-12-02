"""Multi-week content calendar from the brand config."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass

from social_autopilot.config import WEEKDAYS, Config
from social_autopilot.llm import LLMProvider, safe_complete
from social_autopilot.utils import extract_json, short_id, stable_hash, strip_dashes

FORMATS = ("text", "carousel", "short video", "image", "thread", "poll")

# Offline idea templates. {kw} is a brand keyword, {aud} the audience.
_IDEA_TEMPLATES = {
    "default": [
        ("A {kw} checklist for {aud}", "five checks that take ten minutes"),
        ("What we learned from a month of {kw}", "numbers first, then the takeaway"),
        ("The {kw} metric nobody tracks", "why it predicts results better"),
        ("{kw}: what to automate and what to keep manual", "a simple rule of thumb"),
        ("A before and after of fixing {kw}", "show the change, not the theory"),
        ("Three {kw} questions to ask this quarter", "turn each into one action"),
        ("How {aud} can start with {kw} on a small budget", "free tools first"),
        ("The cost of ignoring {kw}", "a rough estimate anyone can redo"),
    ],
}


@dataclass
class CalendarEntry:
    id: str
    date: str
    time: str
    timezone: str
    week: int
    pillar: str
    topic: str
    angle: str
    format: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> CalendarEntry:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


def schedule_slots(config: Config) -> list[tuple[int, dt.date, str]]:
    """Return (week, date, time) slots for the whole calendar.

    Week N is the 7 day window starting N weeks after calendar.start, so no
    post is ever scheduled before the start date. Posts land on the configured
    weekdays; when posts_per_week exceeds the number of days, the extra posts
    go on the same days three hours later.
    """
    cal = config.calendar
    wanted = {WEEKDAYS.index(d) for d in cal.days}
    base_hour, minute = (int(x) for x in cal.time.split(":"))
    slots: list[tuple[int, dt.date, str]] = []
    for week in range(cal.weeks):
        window = [cal.start + dt.timedelta(days=7 * week + n) for n in range(7)]
        days = [d for d in window if d.weekday() in wanted]
        for i in range(cal.posts_per_week):
            round_ = i // len(days)
            hour = (base_hour + 3 * round_) % 24
            slots.append((week + 1, days[i % len(days)], f"{hour:02d}:{minute:02d}"))
    slots.sort(key=lambda s: (s[1], s[2]))
    return slots


def offline_ideas(config: Config, count: int) -> list[tuple[str, str, str]]:
    """Deterministic (topic, angle, format) tuples with no repeats."""
    keywords = config.brand.keywords or [config.brand.niche]
    templates = _IDEA_TEMPLATES["default"]
    aud = config.brand.audience_short
    seed = stable_hash(config.brand.name, config.brand.niche)
    ideas: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    combos = len(templates) * len(keywords)
    i = 0
    while len(ideas) < count:
        t_idx = (seed + i) % len(templates)
        k_idx = (i // len(templates) + i) % len(keywords)
        topic_t, angle = templates[t_idx]
        topic = topic_t.format(kw=keywords[k_idx], aud=aud)
        topic = topic[:1].upper() + topic[1:]
        if i >= combos * 2:
            topic = f"{topic} (part {i // combos})"
        if topic.lower() not in seen:
            seen.add(topic.lower())
            ideas.append((topic, angle, FORMATS[(seed + len(ideas)) % len(FORMATS)]))
        i += 1
    return ideas


def _llm_ideas(
    config: Config, pillars: list[str], llm: LLMProvider
) -> list[tuple[str, str, str]] | None:
    brand = config.brand
    numbered = "\n".join(f"{n + 1}. pillar: {p}" for n, p in enumerate(pillars))
    pillar_notes = "\n".join(
        f"- {p.name}: {p.description}" for p in config.pillars if p.description
    )
    prompt = (
        f"Brand: {brand.name}\nNiche: {brand.niche}\nAudience: {brand.audience or 'general'}\n"
        f"Goal: {config.goal}\n{brand.voice_summary()}\n"
        f"Keywords: {', '.join(brand.keywords) or 'none'}\n"
        f"Pillars:\n{pillar_notes or '(names only)'}\n\n"
        f"Write {len(pillars)} distinct post ideas, one per line item below, matching the "
        f"pillar given:\n{numbered}\n\n"
        'Return only a JSON array. Each item: {"topic": short specific title, '
        '"angle": one sentence on the take or proof, "format": one of '
        f"{', '.join(FORMATS)}}}. No em dashes, no hype words."
    )
    data = extract_json(safe_complete(llm, prompt, system="You plan social media calendars."))
    if not isinstance(data, list) or len(data) != len(pillars):
        return None
    ideas = []
    for item in data:
        if not isinstance(item, dict) or not str(item.get("topic", "")).strip():
            return None
        fmt = str(item.get("format", "text")).lower()
        ideas.append(
            (
                strip_dashes(str(item["topic"]).strip()),
                strip_dashes(str(item.get("angle", "")).strip()),
                fmt if fmt in FORMATS else "text",
            )
        )
    return ideas


def build_calendar(config: Config, llm: LLMProvider | None = None) -> list[CalendarEntry]:
    slots = schedule_slots(config)
    pillar_names = [p.name for p in config.pillars]
    assigned = [pillar_names[i % len(pillar_names)] for i in range(len(slots))]
    ideas = None
    if llm is not None and not llm.is_offline:
        ideas = _llm_ideas(config, assigned, llm)
    if ideas is None:
        ideas = offline_ideas(config, len(slots))
    entries = []
    for (week, day, time), pillar, (topic, angle, fmt) in zip(slots, assigned, ideas, strict=True):
        entries.append(
            CalendarEntry(
                id=short_id(day.isoformat(), time, topic),
                date=day.isoformat(),
                time=time,
                timezone=config.calendar.timezone,
                week=week,
                pillar=pillar,
                topic=topic,
                angle=angle,
                format=fmt,
            )
        )
    return entries


def calendar_markdown(entries: list[CalendarEntry], title: str = "Content calendar") -> str:
    lines = [
        f"# {title}",
        "",
        "| Date | Time | Pillar | Format | Topic |",
        "| --- | --- | --- | --- | --- |",
    ]
    for e in entries:
        topic = e.topic.replace("|", "/")
        lines.append(f"| {e.date} | {e.time} {e.timezone} | {e.pillar} | {e.format} | {topic} |")
    return "\n".join(lines) + "\n"
