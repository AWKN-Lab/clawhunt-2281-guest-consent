"""Thin API handlers for S5-IP-005 (no server; returns (status, body)).

Endpoints (mirroring the platform task text):
- POST / GET / DELETE /api/ip/projects/{id}/consents
- POST /api/ip/projects/{id}/process  -> 409 with a missing list
- POST /api/ip/projects/{id}/generate-clips (needs "clips" scope)
- POST /api/ip/projects/{id}/generate-intro (needs "episode" scope)
"""
from __future__ import annotations

from . import consent as domain
from .store import StoreError


def consent_to_dict(c):
    return {
        "id": c.id,
        "project_id": c.project_id,
        "guest_display_name": c.guest_display_name,
        "consent_doc_no": c.consent_doc_no,
        "scopes": sorted(c.scopes),
        "valid_from": c.valid_from.isoformat(),
        "valid_until": c.valid_until.isoformat(),
        "attachment_key": c.attachment_key,
        "attachment_size_bytes": c.attachment_size_bytes,
        "recorded_by": c.recorded_by,
    }


def post_consent(store, project_id, payload, today):
    try:
        c = store.add_consent(project_id, payload, today)
    except StoreError as exc:
        return exc.status, {"error": exc.error}
    return 201, consent_to_dict(c)


def get_consents(store, project_id):
    project = store.projects.get(project_id)
    if project is None:
        return 404, {"error": "project_not_found"}
    return 200, [consent_to_dict(c)
                 for c in store.project_consents(project_id)]


def delete_consent(store, project_id, consent_id, today):
    try:
        store.delete_consent(project_id, consent_id, today)
    except StoreError as exc:
        return exc.status, {"error": exc.error}
    project = store.projects[project_id]
    # M6: recompute on read; the stored snapshot alone is not trusted.
    store.refresh_status(project, today)
    return 200, {"consent_status": project.consent_status}


def process_project(store, project_id, today):
    project = store.projects.get(project_id)
    if project is None:
        return 404, {"error": "project_not_found"}
    # M6: recompute from "today" before answering, so natural expiry
    # is reflected even with no add/delete since registration.
    store.refresh_status(project, today)
    consents = store.project_consents(project_id)
    missing = domain.missing_list(project, consents, today)
    if missing:
        return 409, {
            "error": "consent_missing",
            "consent_status": project.consent_status,
            "missing": missing,
        }
    return 200, {"ok": True, "consent_status": project.consent_status}


def _require_scope(store, project_id, guest_display_name, action, today):
    """Returns (consent, error_body_or_None) for a generation action."""
    project = store.projects.get(project_id)
    if project is None:
        return None, (404, {"error": "project_not_found"})
    for c in store.project_consents(project_id):
        if c.guest_display_name != guest_display_name:
            continue
        if not domain.is_valid(c, today):
            return None, (409, {
                "error": "consent_not_valid",
                "guest_display_name": guest_display_name,
            })
        if action not in c.scopes:
            return None, (403, {
                "error": "scope_not_granted",
                "guest_display_name": guest_display_name,
                "scope": action,
            })
        return c, None
    return None, (409, {
        "error": "consent_missing",
        "guest_display_name": guest_display_name,
        "missing": ["valid_consent"],
    })


def generate_clips(store, project_id, guest_display_name, today):
    _, err = _require_scope(store, project_id, guest_display_name,
                            "clips", today)
    if err is not None:
        return err
    return 200, {"ok": True, "action": "clips",
                 "guest_display_name": guest_display_name}


def generate_intro(store, project_id, guest_display_name, today):
    _, err = _require_scope(store, project_id, guest_display_name,
                            "episode", today)
    if err is not None:
        return err
    return 200, {"ok": True, "action": "episode",
                 "guest_display_name": guest_display_name}
