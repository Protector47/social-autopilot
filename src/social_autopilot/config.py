"""Load and validate the YAML project config."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from social_autopilot.platforms import normalize_platforms

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULT_PILLARS = (
    ("Lessons", "A specific mistake or lesson and what to do instead."),
    ("How to", "A short, practical walkthrough of one task."),
    ("Myth vs fact", "A common belief in the niche and what the evidence says."),
    ("Behind the scenes", "How the work actually gets done, with real numbers."),
)


class ConfigError(ValueError):
    """Raised for a missing or invalid config value."""


@dataclass
class Pillar:
    name: str
    description: str = ""


@dataclass
class Brand:
    name: str
    niche: str
    audience: str = ""
    tone: list[str] = field(default_factory=lambda: ["clear", "practical"])
    do: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    cta_url: str = ""

    @property
    def audience_short(self) -> str:
        """First audience phrase without qualifiers, for use inside sentences."""
        first = self.audience.split(",")[0].strip()
        first = re.split(r"\s(?:with|who|that|doing|in|at|from|running)\s", first)[0].strip()
        return first or "teams"

    @property
    def topic_short(self) -> str:
        """A short subject for the niche, preferring the first keyword."""
        if self.keywords:
            return self.keywords[0]
        return re.split(r"\s(?:and|for|of|to)\s", self.niche)[0].strip() or self.niche

    def voice_summary(self) -> str:
        parts = [f"Tone: {', '.join(self.tone)}."]
        if self.do:
            parts.append(f"Do: {'; '.join(self.do)}.")
        if self.avoid:
            parts.append(f"Avoid: {'; '.join(self.avoid)}.")
        return " ".join(parts)


@dataclass
class CalendarSettings:
    start: dt.date
    weeks: int = 4
    posts_per_week: int = 3
    days: list[str] = field(default_factory=lambda: ["mon", "wed", "fri"])
    time: str = "09:00"
    timezone: str = "UTC"


@dataclass
class Config:
    brand: Brand
    goal: str
    pillars: list[Pillar]
    calendar: CalendarSettings
    platforms: list[str]
    llm_provider: str = "auto"
    llm_model: str | None = None
    state_dir: Path = Path(".social-autopilot")
    analytics_csv: Path | None = None
    base_dir: Path = Path(".")


def _as_list(value: Any, key: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, (str, int, float)) for v in value):
        return [str(v) for v in value]
    raise ConfigError(f"'{key}' must be a string or a list of strings")


def _parse_date(value: Any) -> dt.date:
    if value is None:
        return next_monday(dt.date.today())
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ConfigError(f"calendar.start must be YYYY-MM-DD, got '{value}'") from exc


def next_monday(today: dt.date) -> dt.date:
    return today + dt.timedelta(days=(7 - today.weekday()) % 7 or 7)


def _parse_time(value: Any) -> str:
    text = str(value or "09:00")
    try:
        parsed = dt.datetime.strptime(text, "%H:%M")
    except ValueError as exc:
        raise ConfigError(f"calendar.time must be HH:MM, got '{text}'") from exc
    return parsed.strftime("%H:%M")


def parse_config(raw: dict[str, Any], base_dir: Path | None = None) -> Config:
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")
    base_dir = base_dir or Path(".")

    brand_raw = raw.get("brand")
    if not isinstance(brand_raw, dict):
        raise ConfigError("'brand' section is required")
    for key in ("name", "niche"):
        if not str(brand_raw.get(key, "")).strip():
            raise ConfigError(f"'brand.{key}' is required")
    voice = brand_raw.get("voice") or {}
    if not isinstance(voice, dict):
        raise ConfigError("'brand.voice' must be a mapping")
    brand = Brand(
        name=str(brand_raw["name"]).strip(),
        niche=str(brand_raw["niche"]).strip(),
        audience=str(brand_raw.get("audience", "")).strip(),
        tone=_as_list(voice.get("tone"), "brand.voice.tone") or ["clear", "practical"],
        do=_as_list(voice.get("do"), "brand.voice.do"),
        avoid=_as_list(voice.get("avoid"), "brand.voice.avoid"),
        keywords=_as_list(brand_raw.get("keywords"), "brand.keywords"),
        cta_url=str(brand_raw.get("cta_url", "")).strip(),
    )

    pillars_raw = raw.get("pillars")
    pillars: list[Pillar] = []
    if pillars_raw:
        if not isinstance(pillars_raw, list):
            raise ConfigError("'pillars' must be a list")
        for item in pillars_raw:
            if isinstance(item, str):
                pillars.append(Pillar(name=item.strip()))
            elif isinstance(item, dict) and item.get("name"):
                pillars.append(
                    Pillar(
                        name=str(item["name"]).strip(),
                        description=str(item.get("description", "")).strip(),
                    )
                )
            else:
                raise ConfigError("each pillar needs a 'name'")
    if not pillars:
        pillars = [Pillar(name, desc) for name, desc in DEFAULT_PILLARS]

    cal_raw = raw.get("calendar") or {}
    if not isinstance(cal_raw, dict):
        raise ConfigError("'calendar' must be a mapping")
    days = [d.lower()[:3] for d in _as_list(cal_raw.get("days"), "calendar.days")]
    for day in days:
        if day not in WEEKDAYS:
            raise ConfigError(f"unknown weekday '{day}', use {', '.join(WEEKDAYS)}")
    weeks = int(cal_raw.get("weeks", 4))
    if not 1 <= weeks <= 26:
        raise ConfigError("calendar.weeks must be between 1 and 26")
    days = days or ["mon", "wed", "fri"]
    posts_per_week = int(cal_raw.get("posts_per_week", len(days)))
    if not 1 <= posts_per_week <= 21:
        raise ConfigError("calendar.posts_per_week must be between 1 and 21")
    calendar = CalendarSettings(
        start=_parse_date(cal_raw.get("start")),
        weeks=weeks,
        posts_per_week=posts_per_week,
        days=days,
        time=_parse_time(cal_raw.get("time")),
        timezone=str(cal_raw.get("timezone", "UTC")),
    )

    try:
        platforms = normalize_platforms(_as_list(raw.get("platforms"), "platforms"))
    except KeyError as exc:
        raise ConfigError(str(exc.args[0])) from exc

    llm_raw = raw.get("llm") or {}
    state_dir = Path(str(raw.get("state_dir", ".social-autopilot")))
    if not state_dir.is_absolute():
        state_dir = base_dir / state_dir
    analytics_raw = (raw.get("analytics") or {}).get("csv")
    analytics_csv = None
    if analytics_raw:
        analytics_csv = Path(str(analytics_raw))
        if not analytics_csv.is_absolute():
            analytics_csv = base_dir / analytics_csv

    goal = str(raw.get("goal", "")).strip() or f"grow an engaged audience for {brand.name}"
    return Config(
        brand=brand,
        goal=goal,
        pillars=pillars,
        calendar=calendar,
        platforms=platforms,
        llm_provider=str(llm_raw.get("provider", "auto")),
        llm_model=llm_raw.get("model"),
        state_dir=state_dir,
        analytics_csv=analytics_csv,
        base_dir=base_dir,
    )


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    return parse_config(raw or {}, base_dir=path.parent)
