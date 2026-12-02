"""Turn one idea into per-platform variants that respect each platform's rules.

Every variant, whether written by a model or by the offline templates, goes
through the same fitting step: hashtags are capped, and if the text is over
the character limit the lowest priority sentences are dropped before any hard
truncation happens. The hook is never dropped.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from social_autopilot.config import Brand
from social_autopilot.llm import LLMProvider, safe_complete
from social_autopilot.packs import ContentPack, build_pack, normalize_hashtags
from social_autopilot.platforms import URL_WEIGHT_X, PlatformRules, get_rules
from social_autopilot.utils import extract_json, stable_hash, strip_dashes

_URL_RE = re.compile(r"https?://\S+")
_HASHTAG_RE = re.compile(r"(?<![\w&])#(\w+)")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

# Which hook style (index into the pack's hooks) leads on each platform.
_HOOK_INDEX = {"linkedin": 3, "x": 2, "instagram": 0, "facebook": 0, "threads": 1, "bluesky": 4}


@dataclass
class Idea:
    topic: str
    angle: str = ""
    pillar: str = ""
    format: str = "text"
    id: str = ""


@dataclass
class Variant:
    platform: str
    text: str
    hashtags: list[str]
    char_count: int
    limit: int
    source: str = "offline"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def measure(rules: PlatformRules, text: str) -> int:
    """Length as the platform counts it. X weights every URL as 23 characters."""
    if rules.name == "x":
        return len(_URL_RE.sub("x" * URL_WEIGHT_X, text))
    return len(text)


def split_hashtags(text: str) -> tuple[str, list[str]]:
    """Remove hashtags from text and return (clean_text, hashtags)."""
    tags = [f"#{m}" for m in _HASHTAG_RE.findall(text)]
    clean = _HASHTAG_RE.sub("", text)
    clean = re.sub(r"[ \t]+", " ", clean)
    clean = re.sub(r" +\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, tags


def _render(rules: PlatformRules, parts: list[str], tags: list[str]) -> str:
    sep = "\n\n" if rules.line_breaks else " "
    body = sep.join(p for p in parts if p)
    if not tags:
        return body
    tag_sep = " " if rules.hashtags_inline else "\n\n"
    return f"{body}{tag_sep}{' '.join(tags)}"


def _hard_truncate(rules: PlatformRules, text: str) -> str:
    if measure(rules, text) <= rules.max_chars:
        return text
    words = text.split(" ")
    while words and measure(rules, " ".join(words) + "...") > rules.max_chars:
        words.pop()
    if not words:
        return text[: max(rules.max_chars - 3, 0)] + "..."
    return " ".join(words).rstrip(",;:") + "..."


def fit(
    rules: PlatformRules, parts: list[str], tags: list[str], *, warn_cap: bool = True
) -> tuple[str, list[str], list[str]]:
    """Fit parts and hashtags inside the platform limit.

    parts[0] is the hook and is always kept. Later parts are dropped from the
    end first, but the last part (usually the call to action) is kept until
    only the hook and CTA remain. Returns (text, kept_tags, warnings).
    warn_cap=False silences the hashtag cap note, for callers that pass a
    deliberately long ranked list and expect it to be cut.
    """
    warnings: list[str] = []
    parts = [strip_dashes(p.strip()) for p in parts if p and p.strip()]
    tags = normalize_hashtags(tags)
    if len(tags) > rules.max_hashtags:
        if warn_cap:
            warnings.append(f"hashtags capped at {rules.max_hashtags}")
        tags = tags[: rules.max_hashtags]

    text = _render(rules, parts, tags)
    dropped = 0
    while measure(rules, text) > rules.max_chars and len(parts) > 2:
        parts.pop(-2)
        dropped += 1
        text = _render(rules, parts, tags)
    while measure(rules, text) > rules.max_chars and tags:
        tags.pop()
        text = _render(rules, parts, tags)
    if measure(rules, text) > rules.max_chars and len(parts) > 1:
        parts.pop()
        dropped += 1
        text = _render(rules, parts, tags)
    if dropped:
        warnings.append(f"dropped {dropped} sentence(s) to fit {rules.max_chars} characters")
    if measure(rules, text) > rules.max_chars:
        text = _hard_truncate(rules, text)
        warnings.append(f"hard truncated to {rules.max_chars} characters")
    if not rules.supports_links and _URL_RE.search(text):
        warnings.append(f"links are not clickable on {rules.label}; consider 'link in bio'")
    return text, tags, warnings


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.split(text.strip()) if s.strip()]


def _pick_cta(platform: str, pack: ContentPack, brand: Brand) -> str:
    ctas = pack.ctas or ["What do you think?"]
    link = next((c for c in ctas if "http" in c), "")
    question = next((c for c in ctas if "?" in c or "comment" in c.lower()), "")
    save = next((c for c in ctas if "save" in c.lower() or "bookmark" in c.lower()), "")
    if platform == "instagram":
        if link:
            return "Link in bio for the full breakdown."
        return save or ctas[0]
    if platform in ("x", "bluesky") and link:
        return link
    if platform in ("linkedin", "facebook", "threads"):
        return question or ctas[0]
    return ctas[0]


def offline_variant(platform: str, brand: Brand, idea: Idea, pack: ContentPack) -> Variant:
    rules = get_rules(platform)
    hooks = pack.hooks or [idea.topic]
    # Rotate the hook style per topic so a calendar does not repeat one opener.
    hook = hooks[(_HOOK_INDEX.get(rules.name, 0) + stable_hash(idea.topic)) % len(hooks)]
    long_caption = pack.captions[-1] if pack.captions else ""
    topic_key = _norm(idea.topic)
    body = [
        s for s in _sentences(long_caption) if _norm(s) != topic_key and _norm(s) not in _norm(hook)
    ]
    if idea.angle and not any(_norm(idea.angle) in _norm(s) for s in body):
        body.insert(0, idea.angle[:1].upper() + idea.angle[1:].rstrip(".") + ".")
    if rules.name in ("x", "bluesky", "threads"):
        body = body[:1]
    cta = _pick_cta(rules.name, pack, brand)
    text, tags, warnings = fit(rules, [hook, *body, cta], pack.hashtags, warn_cap=False)
    return Variant(
        platform=rules.name,
        text=text,
        hashtags=tags,
        char_count=measure(rules, text),
        limit=rules.max_chars,
        source="offline",
        warnings=warnings,
    )


def _llm_variants(
    platforms: list[str], brand: Brand, idea: Idea, pack: ContentPack, goal: str, llm: LLMProvider
) -> dict[str, str] | None:
    rules_text = "\n".join(f"- {get_rules(p).name}: {get_rules(p).describe()}" for p in platforms)
    prompt = (
        f"Brand: {brand.name}. Niche: {brand.niche}. Audience: {brand.audience or 'general'}.\n"
        f"{brand.voice_summary()}\nGoal: {goal or 'engagement'}.\n"
        f"Idea: {idea.topic}\nAngle: {idea.angle or 'pick the most useful one'}\n"
        f"Suggested hashtags: {' '.join(pack.hashtags)}\n"
        f"Link to use when a link fits: {brand.cta_url or 'none'}\n\n"
        f"Write one post per platform, following these rules:\n{rules_text}\n\n"
        "Open each post with a strong first line. End with a clear call to action. "
        "Put hashtags at the end. Return only a JSON object mapping platform name to post "
        "text. No em dashes, no hype words, no emojis on LinkedIn."
    )
    data = extract_json(safe_complete(llm, prompt, system="You adapt posts across platforms."))
    if not isinstance(data, dict):
        return None
    out: dict[str, str] = {}
    for platform in platforms:
        name = get_rules(platform).name
        value = data.get(name) or (data.get("twitter") if name == "x" else None)
        if isinstance(value, str) and value.strip():
            out[name] = value
    return out or None


def llm_text_to_variant(platform: str, raw: str, pack: ContentPack, source: str) -> Variant:
    rules = get_rules(platform)
    clean, tags = split_hashtags(strip_dashes(raw))
    blocks = [b for b in re.split(r"\n\s*\n", clean) if b.strip()]
    if len(blocks) <= 1:
        blocks = _sentences(clean)
    text, kept, warnings = fit(rules, blocks, tags or pack.hashtags, warn_cap=bool(tags))
    return Variant(
        platform=rules.name,
        text=text,
        hashtags=kept,
        char_count=measure(rules, text),
        limit=rules.max_chars,
        source=source,
        warnings=warnings,
    )


def rewrite_idea(
    brand: Brand,
    idea: Idea,
    platforms: list[str],
    *,
    goal: str = "",
    llm: LLMProvider | None = None,
    pack: ContentPack | None = None,
) -> list[Variant]:
    """Return one variant per platform, in the order given."""
    pack = pack or build_pack(
        brand, idea.topic, angle=idea.angle, pillar=idea.pillar, goal=goal, llm=llm
    )
    llm_texts: dict[str, str] = {}
    if llm is not None and not llm.is_offline:
        llm_texts = _llm_variants(platforms, brand, idea, pack, goal, llm) or {}
    variants = []
    for platform in platforms:
        name = get_rules(platform).name
        if name in llm_texts:
            variants.append(llm_text_to_variant(name, llm_texts[name], pack, llm.name))
        else:
            variants.append(offline_variant(name, brand, idea, pack))
    return variants
