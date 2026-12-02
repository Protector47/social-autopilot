"""Small helpers shared across modules."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_JSON_BLOCK_RE = re.compile(r"(\{.*\}|\[.*\])", re.DOTALL)


def slugify(text: str, max_len: int = 48) -> str:
    """Lowercase ASCII slug, safe for file names and ids."""
    slug = _SLUG_RE.sub("-", text.lower()).strip("-")
    return slug[:max_len].rstrip("-") or "item"


def stable_hash(*parts: str) -> int:
    """Deterministic integer hash (Python's hash() is salted per process)."""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def stable_choice(options: Sequence[T], *seed: str) -> T:
    """Pick an element deterministically from a seed."""
    if not options:
        raise ValueError("stable_choice needs at least one option")
    return options[stable_hash(*seed) % len(options)]


def short_id(*parts: str) -> str:
    """Eight hex character id derived from content."""
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:8]


def write_json(path: str | Path, data: Any) -> None:
    """Write JSON atomically so an interrupted run never leaves a half file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False, sort_keys=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def extract_json(text: str) -> Any | None:
    """Pull the first JSON object or array out of an LLM response.

    Models often wrap JSON in prose or code fences. Returns None when nothing
    parses, so callers can fall back to deterministic templates.
    """
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    for candidate in (cleaned, *(_JSON_BLOCK_RE.findall(cleaned) or [])):
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
    return None


def strip_dashes(text: str) -> str:
    """Replace em and en dashes with plain punctuation.

    LLM output tends to lean on these. The project style avoids them.
    """
    text = re.sub(r"\s*\u2014\s*", ", ", text)
    text = re.sub(r"(\d)\u2013(\d)", r"\1-\2", text)
    return re.sub(r"\s*\u2013\s*", ", ", text)
