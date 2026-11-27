"""Guest-consent domain rules for S5-IP-005.

Pure functions, no I/O, no framework. Dates are plain ``datetime.date``
objects; "today" is always injected so tests never depend on the wall clock.

Rules (from the platform task text):
- A consent is valid only while valid_from <= today <= valid_until.
  A valid_until earlier than today is invalid.
- Registration is limited to the project guest list: a consent may only
  be registered for a guest named in the project's guest_names. An
  unrelated person's consent is refused at registration (M4).
- Talk / lecture projects need at least 1 valid guest consent before
  a recording may enter AI processing.
- Live projects need every guest in guest_names to hold a valid consent.
  A live project with an empty guest_names list never passes processing
  (M5).
- Recording processing additionally requires the consent to carry the
  "voice" scope: empty scopes, or scopes without "voice", do not pass
  the processing check (M5).
- scopes without "clips" forbids clip-script generation; scopes without
  "episode" forbids programme-intro generation.
- consent_status is missing / partial / complete. It is recomputed on
  every read / validity decision from the injected "today", so a consent
  that expires naturally (valid_until earlier than today) stops counting
  as complete without any add/delete (M6). The stored value is only a
  cache, never the source of truth.
- Attachment intake checks the file extension, the declared size
  (<= 10MB) and that the declared size matches the actual bytes the
  caller supplies. Declared size and the caller-supplied actual length
  must both be plain integers: booleans and every other non-integer
  type are refused with 400 attachment_size_type_invalid (M14). When
  the caller supplies neither actual bytes nor an actual length, only
  the declared size is checked; the sample validates only what the
  caller passes in: it does not inspect a real file header or real
  stored bytes; production must use trusted object-storage metadata
  (M7, M14).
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
    attachment_size_bytes: int = 0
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


def is_effective(consent: Consent, today: date) -> bool:
    """Date-valid AND usable for recording processing (M5).

    Recording processing needs the "voice" scope: a consent with empty
    scopes, or scopes without "voice", authorises nothing for recording
    processing even while its dates are valid.
    """
    if not is_valid(consent, today):
        return False
    if not consent.scopes:
        return False
    return "voice" in consent.scopes


def valid_consents(consents, today: date):
    return [c for c in consents if is_valid(c, today)]


def effective_consents(consents, today: date):
    """Consents that actually authorise recording processing."""
    return [c for c in consents if is_effective(c, today)]


def missing_list(project: Project, consents, today: date):
    """Who lacks what, for the 409 response body.

    Each entry names the guest and the missing item, so the caller can
    tell the buyer exactly which guest is missing which authorisation.
    """
    valid = effective_consents(consents, today)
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
    # live: an empty guest list can never pass: nobody is verified.
    if not project.guest_names:
        entries.append({
            "guest_display_name": None,
            "missing": ["guest_list"],
            "reason": "live_guest_list_empty",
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
    """missing / partial / complete, recomputed from "today" on every read.

    Never trust a stored snapshot: callers must recompute with the
    current injected date, so natural expiry flips complete back to
    missing/partial with no add/delete (M6). Only effective consents
    (date-valid and carrying "voice") count.
    """
    valid = effective_consents(consents, today)
    if not valid:
        return "missing"
    if project.kind in ("talk", "lecture"):
        return "complete"
    if not project.guest_names:
        return "missing"
    valid_names = {c.guest_display_name for c in valid}
    if all(name in valid_names for name in project.guest_names):
        return "complete"
    return "partial"


def scope_allows(consent: Consent, action: str, today: date) -> bool:
    """Clip/intro generation needs a valid consent holding that scope."""
    if not is_valid(consent, today):
        return False
    return action in consent.scopes
