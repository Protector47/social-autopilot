"""Hooks, captions, calls to action, and hashtag sets.

The offline path is deterministic: the same idea always produces the same
pack, which keeps tests stable and makes drafts reviewable in diffs.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from social_autopilot.config import Brand
from social_autopilot.llm import LLMProvider, safe_complete
from social_autopilot.utils import extract_json, stable_choice, stable_hash, strip_dashes

_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
    "your",
    "you",
    "our",
    "we",
    "that",
    "this",
    "what",
    "why",
    "when",
    "do",
    "does",
    "most",
    "make",
    "vs",
    "into",
    "than",
}

HOOK_STYLES = ("question", "contrarian", "number", "mistake", "result")

# Hooks treat the topic as a standalone sentence so any title reads naturally.
_HOOK_TEMPLATES = {
    "question": [
        "{topic}. Sound familiar?",
        "{topic}. Is this on your list yet?",
    ],
    "contrarian": [
        "{topic}. Most of the advice on this is backwards.",
        "{topic}. The usual fix makes it worse.",
    ],
    "number": [
        "{topic}: 3 things to check first.",
        "{topic}, in 5 steps.",
    ],
    "mistake": [
        "{topic}. The mistake is usually simpler than people think.",
        "{topic}. I got this wrong for years.",
    ],
    "result": [
        "{topic}. Here is what actually worked.",
        "{topic}. One change made the difference.",
    ],
}
_QUESTION_WORDS = (
    "why ",
    "how ",
    "what ",
    "when ",
    "where ",
    "who ",
    "which ",
    "is ",
    "are ",
    "do ",
    "does ",
    "can ",
    "should ",
)

CTA_LIBRARY = {
    "comment": [
        "What is your take? Reply below.",
        "How do you handle this today? Tell me in the comments.",
    ],
    "save": [
        "Save this for your next planning session.",
        "Bookmark this so you have it when you need it.",
    ],
    "follow": [
        "Follow for one practical {niche_short} tip a week.",
        "Follow along if you want more posts like this.",
    ],
    "link": [
        "Full breakdown here: {url}",
        "Read the long version: {url}",
    ],
    "share": [
        "Share this with someone who is dealing with it right now.",
    ],
}


@dataclass
class ContentPack:
    topic: str
    hooks: list[str] = field(default_factory=list)
    captions: list[str] = field(default_factory=list)
    ctas: list[str] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    source: str = "offline"

    def to_dict(self) -> dict:
        return asdict(self)


def to_hashtag(phrase: str) -> str:
    """Turn a phrase into a CamelCase hashtag. Returns '' if nothing usable."""
    words = _WORD_RE.findall(phrase.replace("#", " "))
    if not words:
        return ""
    tag = "".join(w[:1].upper() + w[1:] for w in words)
    if tag.isdigit() or len(tag) > 30:
        return ""
    return f"#{tag}"


def normalize_hashtags(tags: list[str], limit: int | None = None) -> list[str]:
    """Clean, dedupe case insensitively, and cap a hashtag list."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in tags:
        tag = to_hashtag(str(raw))
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            result.append(tag)
    return result[:limit] if limit is not None else result


def keywords_from_text(text: str, limit: int = 5) -> list[str]:
    words = [w.lower() for w in _WORD_RE.findall(text)]
    out: list[str] = []
    for word in words:
        if word not in _STOPWORDS and len(word) > 3 and word not in out:
            out.append(word)
    return out[:limit]


def _stem(word: str) -> str:
    return word.lower()[:5]


def seo_hashtags(brand: Brand, topic: str, pillar: str = "", limit: int = 10) -> list[str]:
    """Rank hashtags for one post.

    Order: brand keywords that overlap the topic, the remaining brand keywords,
    up to two longer topic terms, the pillar, then niche terms. Keywords lead
    because they are the phrases the account wants to be found for; the
    overlap check puts the most relevant ones inside tight platform caps.
    """
    topic_stems = {_stem(w) for w in keywords_from_text(topic, limit=8)}
    matching, others = [], []
    for kw in brand.keywords:
        kw_stems = {_stem(w) for w in _WORD_RE.findall(kw)}
        (matching if kw_stems & topic_stems else others).append(kw)
    topic_terms = [w for w in keywords_from_text(topic, limit=6) if len(w) >= 6][:2]
    candidates = matching + others + topic_terms
    if pillar:
        candidates.append(pillar)
    candidates.extend(keywords_from_text(brand.niche, limit=2))
    return normalize_hashtags(candidates, limit=limit)


def _topic_sentence(topic: str) -> str:
    text = " ".join(topic.split()).rstrip(".?!:")
    return text[:1].upper() + text[1:]


def offline_hooks(brand: Brand, topic: str, count: int = 5) -> list[str]:
    sentence = _topic_sentence(topic)
    is_question = sentence.lower().startswith(_QUESTION_WORDS)
    hooks = []
    for style in HOOK_STYLES[:count]:
        if style == "question" and is_question:
            hooks.append(f"{sentence}?")
            continue
        template = stable_choice(_HOOK_TEMPLATES[style], brand.name, topic, style)
        hooks.append(template.format(topic=sentence))
    return hooks


def offline_ctas(brand: Brand, topic: str, goal: str = "") -> list[str]:
    kinds = ["comment", "save", "follow", "share"]
    goal_lc = goal.lower()
    link_goals = ("signup", "sign up", "traffic", "lead", "sale")
    if brand.cta_url and any(w in goal_lc for w in link_goals):
        kinds.insert(0, "link")
    elif brand.cta_url:
        kinds.append("link")
    values = {"niche_short": brand.topic_short.lower(), "url": brand.cta_url}
    return [stable_choice(CTA_LIBRARY[k], topic, k).format(**values) for k in kinds]


def offline_captions(brand: Brand, topic: str, angle: str = "") -> list[str]:
    """Two captions: a one liner and a short paragraph.

    Offline captions are scaffolding for a human to finish. They state the
    topic and angle plainly and leave the specifics to the reviewer.
    """
    sentence = _topic_sentence(topic)
    angle_clean = angle.strip().rstrip(".")
    if angle_clean:
        angle_line = f"The short version: {angle_clean[:1].lower() + angle_clean[1:]}."
    else:
        angle_line = f"Written for {brand.audience_short} working on {brand.topic_short.lower()}."
    closers = (
        "Pick one thing to change this week and measure it.",
        "Try it on one client or project first, then roll it out.",
    )
    closer = closers[stable_hash(brand.name, topic) % len(closers)]
    return [f"{sentence}. {angle_line}", f"{sentence}. {angle_line} {closer}"]


def build_pack(
    brand: Brand,
    topic: str,
    *,
    angle: str = "",
    pillar: str = "",
    goal: str = "",
    llm: LLMProvider | None = None,
) -> ContentPack:
    """Generate a hook, caption, CTA, and hashtag pack for one idea."""
    offline = ContentPack(
        topic=topic,
        hooks=offline_hooks(brand, topic),
        captions=offline_captions(brand, topic, angle),
        ctas=offline_ctas(brand, topic, goal),
        hashtags=seo_hashtags(brand, topic, pillar),
    )
    if llm is None or llm.is_offline:
        return offline

    prompt = (
        f"Brand: {brand.name}. Niche: {brand.niche}. Audience: {brand.audience or 'general'}.\n"
        f"{brand.voice_summary()}\nGoal: {goal or 'engagement'}.\n"
        f"Post topic: {topic}\nAngle: {angle or 'pick the most useful one'}\n\n"
        "Return only JSON with keys hooks (5 strings, each under 120 characters, varied "
        "styles: question, contrarian, number, mistake, result), captions (2 strings: one "
        "short, one 3 to 4 sentences), ctas (4 strings), hashtags (8 to 10 strings, "
        "searchable terms people actually use, no spaces). Do not use em dashes."
    )
    data = extract_json(safe_complete(llm, prompt, system="You write social media copy."))
    if not isinstance(data, dict):
        return offline

    def strings(key: str, fallback: list[str]) -> list[str]:
        value = data.get(key)
        if isinstance(value, list):
            clean = [strip_dashes(str(v)).strip() for v in value if str(v).strip()]
            if clean:
                return clean
        return fallback

    hashtags = normalize_hashtags(strings("hashtags", []), limit=10) or offline.hashtags
    return ContentPack(
        topic=topic,
        hooks=strings("hooks", offline.hooks),
        captions=strings("captions", offline.captions),
        ctas=strings("ctas", offline.ctas),
        hashtags=hashtags,
        source=llm.name,
    )
