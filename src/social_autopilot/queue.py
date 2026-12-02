"""Draft queue with an explicit approval gate.

Nothing can be published unless a human approved it. Approval records a hash
of the exact text, and the publisher refuses to send if the text changed after
approval, so an edit always needs a fresh approval.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from social_autopilot.utils import read_json, short_id, write_json

STATUSES = ("draft", "approved", "rejected", "published", "failed")


class QueueError(ValueError):
    """Raised for an unknown draft id or an invalid state change."""


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Draft:
    id: str
    entry_id: str
    platform: str
    text: str
    hashtags: list[str] = field(default_factory=list)
    topic: str = ""
    pillar: str = ""
    scheduled_date: str = ""
    scheduled_time: str = ""
    timezone: str = "UTC"
    status: str = "draft"
    source: str = "offline"
    warnings: list[str] = field(default_factory=list)
    created_at: str = ""
    approved_at: str = ""
    approved_hash: str = ""
    published_at: str = ""
    remote_id: str = ""
    remote_url: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Draft:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    @property
    def approval_valid(self) -> bool:
        return self.status == "approved" and self.approved_hash == text_hash(self.text)


class DraftQueue:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        raw = read_json(self.path, default={"drafts": []})
        self.drafts: list[Draft] = [Draft.from_dict(d) for d in raw.get("drafts", [])]

    def save(self) -> None:
        write_json(self.path, {"version": 1, "drafts": [d.to_dict() for d in self.drafts]})

    def get(self, draft_id: str) -> Draft:
        matches = [d for d in self.drafts if d.id == draft_id or d.id.startswith(draft_id)]
        if not matches:
            raise QueueError(f"no draft with id '{draft_id}'")
        if len(matches) > 1:
            raise QueueError(f"id prefix '{draft_id}' is ambiguous")
        return matches[0]

    def find(self, entry_id: str, platform: str) -> Draft | None:
        for d in self.drafts:
            if d.entry_id == entry_id and d.platform == platform:
                return d
        return None

    def add(self, draft: Draft, *, replace_drafts: bool = False) -> tuple[Draft, bool]:
        """Add a draft. Returns (draft_in_queue, added).

        An existing item for the same entry and platform is kept as is, so a
        re-run never overwrites human edits or approvals. With
        replace_drafts=True, items still in 'draft' status get the new text.
        """
        existing = self.find(draft.entry_id, draft.platform)
        if existing is not None:
            if replace_drafts and existing.status == "draft":
                existing.text = draft.text
                existing.hashtags = draft.hashtags
                existing.warnings = draft.warnings
                existing.source = draft.source
                return existing, True
            return existing, False
        if not draft.id:
            draft.id = short_id(draft.entry_id, draft.platform)
        draft.created_at = draft.created_at or utc_now()
        self.drafts.append(draft)
        return draft, True

    def filter(self, status: str | None = None, platform: str | None = None) -> list[Draft]:
        out = self.drafts
        if status:
            if status not in STATUSES:
                raise QueueError(f"unknown status '{status}', use {', '.join(STATUSES)}")
            out = [d for d in out if d.status == status]
        if platform:
            out = [d for d in out if d.platform == platform]
        return sorted(out, key=lambda d: (d.scheduled_date, d.scheduled_time, d.platform))

    def approve(self, draft_id: str) -> Draft:
        draft = self.get(draft_id)
        if draft.status == "published":
            raise QueueError(f"draft {draft.id} is already published")
        draft.status = "approved"
        draft.approved_at = utc_now()
        draft.approved_hash = text_hash(draft.text)
        draft.error = ""
        return draft

    def reject(self, draft_id: str) -> Draft:
        draft = self.get(draft_id)
        if draft.status == "published":
            raise QueueError(f"draft {draft.id} is already published")
        draft.status = "rejected"
        draft.approved_hash = ""
        return draft

    def edit(self, draft_id: str, text: str) -> Draft:
        """Replace the text. Any approval is revoked."""
        draft = self.get(draft_id)
        if draft.status == "published":
            raise QueueError(f"draft {draft.id} is already published")
        if not text.strip():
            raise QueueError("new text is empty")
        draft.text = text.strip()
        draft.status = "draft"
        draft.approved_hash = ""
        draft.approved_at = ""
        return draft

    def mark_published(self, draft: Draft, remote_id: str, remote_url: str) -> None:
        draft.status = "published"
        draft.published_at = utc_now()
        draft.remote_id = remote_id
        draft.remote_url = remote_url
        draft.error = ""

    def mark_failed(self, draft: Draft, error: str) -> None:
        draft.status = "failed"
        draft.error = error[:500]
        draft.approved_hash = ""

    def prune_drafts(self, keep_entry_ids: set[str]) -> int:
        """Drop unapproved drafts whose calendar entry no longer exists.

        Approved, published, failed, and rejected items are kept for the record.
        """
        before = len(self.drafts)
        self.drafts = [
            d for d in self.drafts if d.status != "draft" or d.entry_id in keep_entry_ids
        ]
        return before - len(self.drafts)

    def counts(self) -> dict[str, int]:
        counts = dict.fromkeys(STATUSES, 0)
        for d in self.drafts:
            counts[d.status] = counts.get(d.status, 0) + 1
        return counts
