"""In-memory store for S5-IP-005 (test/sample stand-in for the DB layer).

One consent per guest per project ("每位嘉宾一条"). Adding or deleting a
consent recomputes the project's consent_status immediately, so the
stored status can never go stale.
"""
from __future__ import annotations

import itertools
import os
from datetime import date

from .consent import (
    ALLOWED_ATTACHMENT_EXTS,
    MAX_ATTACHMENT_BYTES,
    SCOPES,
    Consent,
    Project,
    compute_status,
)


class StoreError(Exception):
    def __init__(self, status: int, error: str):
        super().__init__(error)
        self.status = status
        self.error = error


class Store:
    def __init__(self):
        self.projects = {}
        self.consents = {}  # consent id -> Consent
        self._ids = itertools.count(1)

    def create_project(self, kind: str, guest_names, project_id=None):
        pid = project_id or "proj-%04d" % next(self._ids)
        project = Project(id=pid, kind=kind, guest_names=list(guest_names))
        self.projects[pid] = project
        return project

    def project_consents(self, project_id: str):
        return [c for c in self.consents.values()
                if c.project_id == project_id]

    def _recompute_status(self, project: Project, today: date):
        project.consent_status = compute_status(
            project, self.project_consents(project.id), today)

    def validate_attachment(self, attachment_key: str, size_bytes: int):
        ext = os.path.splitext(attachment_key)[1].lower()
        if ext not in ALLOWED_ATTACHMENT_EXTS:
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        if size_bytes > MAX_ATTACHMENT_BYTES:
            raise StoreError(
                400, "attachment_too_large: %d bytes" % size_bytes)

    def add_consent(self, project_id: str, payload: dict, today: date):
        project = self.projects.get(project_id)
        if project is None:
            raise StoreError(404, "project_not_found")
        scopes = payload.get("scopes") or []
        unknown = [s for s in scopes if s not in SCOPES]
        if unknown:
            raise StoreError(400, "unknown_scope: %s" % ",".join(unknown))
        valid_from = payload["valid_from"]
        valid_until = payload["valid_until"]
        if valid_from > valid_until:
            raise StoreError(400, "valid_from_after_valid_until")
        guest = payload["guest_display_name"]
        for existing in self.project_consents(project_id):
            if existing.guest_display_name == guest:
                raise StoreError(409, "duplicate_consent_for_guest: %s" % guest)
        self.validate_attachment(payload.get("attachment_key", ""),
                                 payload.get("attachment_size_bytes", 0))
        consent = Consent(
            id="c-%04d" % next(self._ids),
            project_id=project_id,
            guest_display_name=guest,
            consent_doc_no=payload.get("consent_doc_no", ""),
            scopes=frozenset(scopes),
            valid_from=valid_from,
            valid_until=valid_until,
            attachment_key=payload.get("attachment_key", ""),
            recorded_by=payload.get("recorded_by", ""),
        )
        self.consents[consent.id] = consent
        self._recompute_status(project, today)
        return consent

    def delete_consent(self, project_id: str, consent_id: str, today: date):
        project = self.projects.get(project_id)
        if project is None:
            raise StoreError(404, "project_not_found")
        consent = self.consents.get(consent_id)
        if consent is None or consent.project_id != project_id:
            raise StoreError(404, "consent_not_found")
        del self.consents[consent_id]
        self._recompute_status(project, today)
        return consent
