"""Guest-consent domain rules for S5-IP-005.

Pure functions, no I/O, no framework. Dates are plain ``datetime.date``
objects; "today" is always injected so tests never depend on the wall clock.

Rules (from the platform task text):
- A consent is valid only while valid_from <= today <= valid_until.
  A valid_until earlier than today is invalid.
- Talk / lecture projects need at least 1 valid guest consent before
  a recording may enter AI processing.
- Live projects need every guest in guest_names to hold a valid consent.
- scopes without "clips" forbids clip-script generation; scopes without
  "episode" forbids programme-intro generation.
- consent_status is missing / partial / complete and is recomputed
  whenever a consent is added or deleted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

SCOPES = ("voice", "portrait", "episode", "clips")
PROJECT_KINDS = ("talk", "lecture", "live")
STATUSES = ("missing", "partial", "complete")

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
ALLOWED_ATTACHMENT_EXTS = (".pdf", ".jpg", ".jpeg", ".png")


@dataclass
class Consent:
    id: str
    project_id: str
    guest_display_name: str
    consent_doc_no: str
    scopes: frozenset = frozenset()
    valid_from: date = field(default_factory=date.today)
    valid_until: date = field(default_factory=date.today)
    attachment_key: str = ""
    recorded_by: str = ""


@dataclass
class Project:
    id: str
    kind: str  # talk | lecture | live
    guest_names: list
    consent_status: str = "missing"


def is_valid(consent: Consent, today: date) -> bool:
    """A consent counts only inside its validity window (inclusive)."""
    return consent.valid_from <= today <= consent.valid_until


def valid_consents(consents, today: date):
    return [c for c in consents if is_valid(c, today)]


def missing_list(project: Project, consents, today: date):
    """Who lacks what, for the 409 response body.

    Each entry names the guest and the missing item, so the caller can
    tell the buyer exactly which guest is missing which authorisation.
    """
    valid = valid_consents(consents, today)
    valid_names = {c.guest_display_name for c in valid}
    entries = []
    if project.kind in ("talk", "lecture"):
        if not valid:
            entries.append({
                "guest_display_name": None,
                "missing": ["valid_consent"],
                "reason": "talk_or_lecture_needs_at_least_one_valid_consent",
            })
        return entries
    # live: every guest in guest_names needs a valid consent
    for name in project.guest_names:
        if name not in valid_names:
            entries.append({
                "guest_display_name": name,
                "missing": ["valid_consent"],
                "reason": "live_guest_without_valid_consent",
            })
    return entries


def can_process(project: Project, consents, today: date) -> bool:
    return not missing_list(project, consents, today)


def compute_status(project: Project, consents, today: date) -> str:
    """missing / partial / complete, recomputed after add/delete."""
    valid = valid_consents(consents, today)
    if not valid:
        return "missing"
    if project.kind in ("talk", "lecture"):
        return "complete"
    valid_names = {c.guest_display_name for c in valid}
    if all(name in valid_names for name in project.guest_names):
        return "complete"
    return "partial"


def scope_allows(consent: Consent, action: str, today: date) -> bool:
    """Clip/intro generation needs a valid consent holding that scope."""
    if not is_valid(consent, today):
        return False
    return action in consent.scopes
