"""Mutation self-proof for S5-IP-005: each mutation must be caught by a check.

Each mutation patches one rule of the correct implementation, then runs
the acceptance scenario that rule protects. A mutation is CAUGHT when
the scenario assertion fails (the check notices the wrong behaviour)
and MISSED when the buggy code still passes the scenario.

M1: process skips the missing-guest check -> AC1 (409, missing lists
    the 3rd guest) must fail.
M2: clips scope gate removed -> AC2 (no-clips consent, clips refused)
    must fail.
M3: expiry check removed (yesterday still valid) -> AC3 must fail.
M4: status not recomputed on delete -> AC4 delete case must fail.
M5: status not recomputed on add -> AC4 add case must fail.
M6: missing list drops the guest name -> AC1 missing-list assertion
    must fail.
M7: episode scope gate removed -> intro-without-episode test must fail.
M8: attachment type check removed -> invalid-type test must fail.

Run: python3 scripts/mutation_check.py
Exit 0 only if all 8 mutations are caught.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import api  # noqa: E402
from src import consent as domain  # noqa: E402
from src.store import Store  # noqa: E402

TODAY = date(2026, 11, 28)
YESTERDAY = TODAY - timedelta(days=1)
NEXT_MONTH = TODAY + timedelta(days=30)
GUESTS = ["嘉宾甲", "嘉宾乙", "嘉宾丙"]


def _payload(guest, scopes=("voice", "portrait", "episode", "clips"),
             valid_until=NEXT_MONTH, attachment_key="consents/doc-001.pdf"):
    return {
        "guest_display_name": guest,
        "consent_doc_no": "DOC-TEST-001",
        "scopes": list(scopes),
        "valid_from": TODAY - timedelta(days=10),
        "valid_until": valid_until,
        "attachment_key": attachment_key,
        "attachment_size_bytes": 1024,
        "recorded_by": "测试登记员",
    }


def _live(store):
    return store.create_project("live", GUESTS)


def _add(store, project_id, guest, **kw):
    status, body = api.post_consent(store, project_id, _payload(guest, **kw),
                                    TODAY)
    assert status == 201, body
    return body


def check(name, violated):
    ok = bool(violated)
    print("%s: %s" % (name, "CAUGHT" if ok else "MISSED"))
    return ok


def m1_process_skips_missing_check():
    orig = domain.missing_list
    domain.missing_list = lambda *a, **k: []
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲")
        _add(store, project.id, "嘉宾乙")
        status, body = api.process_project(store, project.id, TODAY)
        # Correct code returns 409; buggy code returns 200.
        return status != 409
    finally:
        domain.missing_list = orig


def m2_clips_gate_removed():
    orig = api._require_scope

    def buggy(store, project_id, guest, action, today):
        if action == "clips":
            return None, None  # allow without checking scopes
        return orig(store, project_id, guest, action, today)

    api._require_scope = buggy
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲",
             scopes=("voice", "portrait", "episode"))
        status, _ = api.generate_clips(store, project.id, "嘉宾甲", TODAY)
        # Correct code refuses with 403; buggy code allows with 200.
        return status != 403
    finally:
        api._require_scope = orig


def m3_expiry_check_removed():
    orig = domain.is_valid
    domain.is_valid = lambda c, today: True
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲", valid_until=YESTERDAY)
        _add(store, project.id, "嘉宾乙")
        _add(store, project.id, "嘉宾丙")
        status, _ = api.process_project(store, project.id, TODAY)
        # Correct code returns 409 (expired consent invalid);
        # buggy code returns 200.
        return status != 409
    finally:
        domain.is_valid = orig


def m4_status_not_recomputed_on_delete():
    store = Store()
    project = _live(store)
    first = _add(store, project.id, "嘉宾甲")
    _add(store, project.id, "嘉宾乙")
    _add(store, project.id, "嘉宾丙")
    assert project.consent_status == "complete"
    orig = Store._recompute_status
    Store._recompute_status = lambda self, p, t: None
    try:
        api.delete_consent(store, project.id, first["id"], TODAY)
    finally:
        Store._recompute_status = orig
    # Correct code drops to partial after the delete; buggy code
    # still reports complete.
    return project.consent_status != "partial"


def m5_status_not_recomputed_on_add():
    store = Store()
    project = _live(store)
    assert project.consent_status == "missing"
    orig = Store._recompute_status
    Store._recompute_status = lambda self, p, t: None
    try:
        _add(store, project.id, "嘉宾甲")
    finally:
        Store._recompute_status = orig
    # Correct code moves to partial after the first add; buggy code
    # still reports missing.
    return project.consent_status != "partial"


def m6_missing_list_drops_guest_name():
    orig = domain.missing_list
    domain.missing_list = lambda p, cs, t: [
        {"missing": ["valid_consent"]} for _ in orig(p, cs, t)]
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲")
        _add(store, project.id, "嘉宾乙")
        status, body = api.process_project(store, project.id, TODAY)
        names = [m.get("guest_display_name") for m in body.get("missing", [])]
        # Correct list names the 3rd guest; buggy list has no name.
        return names != ["嘉宾丙"]
    finally:
        domain.missing_list = orig


def m7_episode_gate_removed():
    orig = api._require_scope

    def buggy(store, project_id, guest, action, today):
        if action == "episode":
            return None, None  # allow without checking scopes
        return orig(store, project_id, guest, action, today)

    api._require_scope = buggy
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲", scopes=("voice", "clips"))
        status, _ = api.generate_intro(store, project.id, "嘉宾甲", TODAY)
        # Correct code refuses with 403; buggy code allows with 200.
        return status != 403
    finally:
        api._require_scope = orig


def m8_attachment_type_check_removed():
    orig = Store.validate_attachment
    Store.validate_attachment = lambda self, key, size: None
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", attachment_key="consents/doc-001.exe"), TODAY)
        # Correct code refuses with 400; buggy code accepts with 201.
        return status != 400
    finally:
        Store.validate_attachment = orig


def main():
    results = [
        check("M1 process-skips-missing-check", m1_process_skips_missing_check()),
        check("M2 clips-gate-removed", m2_clips_gate_removed()),
        check("M3 expiry-check-removed", m3_expiry_check_removed()),
        check("M4 status-not-recomputed-on-delete", m4_status_not_recomputed_on_delete()),
        check("M5 status-not-recomputed-on-add", m5_status_not_recomputed_on_add()),
        check("M6 missing-list-drops-guest-name", m6_missing_list_drops_guest_name()),
        check("M7 episode-gate-removed", m7_episode_gate_removed()),
        check("M8 attachment-type-check-removed", m8_attachment_type_check_removed()),
    ]
    caught = sum(results)
    print("MUTATION CHECK: %s (%d/%d caught)"
          % ("PASS" if caught == len(results) else "FAIL",
             caught, len(results)))
    return 0 if caught == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
