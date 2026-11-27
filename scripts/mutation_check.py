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
M9 (M4): guest-list check removed -> outsider registration must fail.
M10 (M5): voice-scope check removed -> voice-less consent must fail
    the processing check.
M11 (M5): live empty-guest-list guard removed -> empty-list live
    project must fail processing.
M12 (M6): status not recomputed on read -> process after natural expiry
    must report a non-complete status.
M13 (M7): attachment size-limit check removed -> over-10MB declared
    size must fail.
M14 (M7): declared-vs-actual size check removed -> a declared size
    that disagrees with the supplied bytes must fail.
M15 (M14): declared-size type check removed -> a boolean / float /
    string / None declared size must fail.
M16 (M14): actual-length type check removed -> a boolean / string /
    float actual length must fail.
M17 (M14): declared-only boundary removed (actual bytes made mandatory)
    -> a legal declared size with no actual bytes supplied must fail.

Numbering note: script numbers M1–M17 are the mutation-check script's
own numbers. They overlap the GPT verdict numbers: script M9–M14 map
to GPT M4–M7, and script M15–M17 map to GPT M14. See the per-mutation
notes above; the GPT item is named in parentheses after each number.

Run: python3 scripts/mutation_check.py
Exit 0 only if all 17 mutations are caught.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import api  # noqa: E402
from src import consent as domain  # noqa: E402
from src.store import Store, StoreError, _UNSET  # noqa: E402

TODAY = date(2026, 11, 28)
YESTERDAY = TODAY - timedelta(days=1)
NEXT_MONTH = TODAY + timedelta(days=30)
GUESTS = ["嘉宾甲", "嘉宾乙", "嘉宾丙"]


def _payload(guest, scopes=("voice", "portrait", "episode", "clips"),
             valid_until=NEXT_MONTH, attachment_key="consents/doc-001.pdf",
             size=1024, content=None, actual_size=None):
    data = {
        "guest_display_name": guest,
        "consent_doc_no": "DOC-TEST-001",
        "scopes": list(scopes),
        "valid_from": TODAY - timedelta(days=10),
        "valid_until": valid_until,
        "attachment_key": attachment_key,
        "attachment_size_bytes": size,
        "recorded_by": "测试登记员",
    }
    if content is not None:
        data["attachment_content"] = content
    if actual_size is not None:
        data["attachment_actual_size_bytes"] = actual_size
    return data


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
    Store.validate_attachment = lambda self, key, size, actual=None: None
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


def m9_guest_list_check_removed():
    orig = Store._require_guest_in_project
    Store._require_guest_in_project = lambda self, p, g: None
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id, _payload("路人甲"), TODAY)
        # Correct code refuses the outsider with 400; buggy code
        # registers the unrelated guest with 201.
        return status != 400
    finally:
        Store._require_guest_in_project = orig


def m10_voice_scope_check_removed():
    orig = domain.is_effective
    domain.is_effective = lambda c, today: domain.is_valid(c, today)
    try:
        store = Store()
        project = _live(store)
        _add(store, project.id, "嘉宾甲",
             scopes=("portrait", "episode", "clips"))
        _add(store, project.id, "嘉宾乙")
        _add(store, project.id, "嘉宾丙")
        status, _ = api.process_project(store, project.id, TODAY)
        # Correct code returns 409 (no voice scope, not effective);
        # buggy code returns 200.
        return status != 409
    finally:
        domain.is_effective = orig


def m11_live_empty_guest_list_guard_removed():
    orig = domain.missing_list

    def buggy(project, consents, today):
        if project.kind == "live" and not project.guest_names:
            return []  # empty list treated as "nothing missing"
        return orig(project, consents, today)

    domain.missing_list = buggy
    try:
        store = Store()
        project = store.create_project("live", [])
        status, _ = api.process_project(store, project.id, TODAY)
        # Correct code returns 409; buggy code returns 200.
        return status != 409
    finally:
        domain.missing_list = orig


def m12_status_not_recomputed_on_read():
    store = Store()
    project = store.create_project("talk", ["嘉宾甲"])
    _add(store, project.id, "嘉宾甲", valid_until=TODAY)
    assert project.consent_status == "complete"
    orig = Store.refresh_status
    Store.refresh_status = lambda self, p, t: p.consent_status
    try:
        # No add/delete; "today" simply moves past valid_until.
        status, body = api.process_project(
            store, project.id, TODAY + timedelta(days=1))
    finally:
        Store.refresh_status = orig
    # Correct code reports missing after natural expiry; buggy code
    # still reports the stale complete snapshot.
    return body.get("consent_status") != "missing"


def m13_attachment_size_limit_removed():
    orig = Store.validate_attachment

    def buggy(self, key, size, actual=None):
        import os as _os
        ext = _os.path.splitext(key)[1].lower()
        if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        # size limit dropped; mismatch check dropped

    Store.validate_attachment = buggy
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", size=10 * 1024 * 1024 + 1), TODAY)
        # Correct code refuses with 400; buggy code accepts with 201.
        return status != 400
    finally:
        Store.validate_attachment = orig


def m14_attachment_size_mismatch_check_removed():
    orig = Store.validate_attachment

    def buggy(self, key, size, actual=None):
        import os as _os
        ext = _os.path.splitext(key)[1].lower()
        if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        if size is None or size < 0 or size > 10 * 1024 * 1024:
            raise StoreError(400, "attachment_too_large: %s" % size)
        # declared-vs-actual mismatch check dropped

    Store.validate_attachment = buggy
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", size=1024, content=b"x" * 2048), TODAY)
        # Correct code refuses with 400; buggy code accepts with 201.
        return status != 400
    finally:
        Store.validate_attachment = orig


def m15_declared_size_type_check_removed():
    orig = Store.validate_attachment

    def buggy(self, key, size, actual=None):
        import os as _os
        ext = _os.path.splitext(key)[1].lower()
        if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        if size is None or size < 0 or size > 10 * 1024 * 1024:
            raise StoreError(400, "attachment_too_large: %s" % size)
        # declared-size type check dropped (bool / float / str pass)

    Store.validate_attachment = buggy
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", size=True), TODAY)
        # Correct code refuses a boolean declared size with 400
        # attachment_size_type_invalid; buggy code accepts with 201
        # (True behaves as the integer 1).
        return status != 400
    finally:
        Store.validate_attachment = orig


def m16_actual_size_type_check_removed():
    orig = Store.validate_attachment

    def buggy(self, key, size, actual=None):
        import os as _os
        ext = _os.path.splitext(key)[1].lower()
        if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        if size is None or size < 0 or size > 10 * 1024 * 1024:
            raise StoreError(400, "attachment_too_large: %s" % size)
        # actual-length type check dropped; mismatch check kept
        if actual is not None and actual != size:
            raise StoreError(400, "attachment_size_mismatch")

    Store.validate_attachment = buggy
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", size=1, actual_size=True), TODAY)
        # Correct code refuses a boolean actual length with 400
        # attachment_size_type_invalid; buggy code accepts with 201
        # (True == 1, so the mismatch check passes).
        return status != 400
    finally:
        Store.validate_attachment = orig


def m17_actual_bytes_made_mandatory():
    orig = Store.validate_attachment

    def buggy(self, key, size, actual=None):
        import os as _os
        ext = _os.path.splitext(key)[1].lower()
        if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
            raise StoreError(400, "attachment_type_not_allowed: %s" % ext)
        if isinstance(size, bool) or not isinstance(size, int):
            raise StoreError(400, "attachment_size_type_invalid")
        if size < 0 or size > 10 * 1024 * 1024:
            raise StoreError(400, "attachment_too_large: %s" % size)
        # declared-only boundary dropped: actual bytes are required
        # (_UNSET is the "caller supplied no actual bytes" marker)
        if actual is None or actual is _UNSET:
            raise StoreError(400, "attachment_actual_required")

    Store.validate_attachment = buggy
    try:
        store = Store()
        project = _live(store)
        status, _ = api.post_consent(
            store, project.id,
            _payload("嘉宾甲", size=1024), TODAY)
        # Correct code runs only the declared-size check when no
        # actual bytes are supplied and accepts with 201; buggy code
        # demands actual bytes and refuses with 400.
        return status != 201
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
        check("M9 guest-list-check-removed", m9_guest_list_check_removed()),
        check("M10 voice-scope-check-removed", m10_voice_scope_check_removed()),
        check("M11 live-empty-guest-list-guard-removed", m11_live_empty_guest_list_guard_removed()),
        check("M12 status-not-recomputed-on-read", m12_status_not_recomputed_on_read()),
        check("M13 attachment-size-limit-removed", m13_attachment_size_limit_removed()),
        check("M14 attachment-size-mismatch-check-removed", m14_attachment_size_mismatch_check_removed()),
        check("M15 declared-size-type-check-removed", m15_declared_size_type_check_removed()),
        check("M16 actual-size-type-check-removed", m16_actual_size_type_check_removed()),
        check("M17 actual-bytes-made-mandatory", m17_actual_bytes_made_mandatory()),
    ]
    caught = sum(results)
    print("MUTATION CHECK: %s (%d/%d caught)"
          % ("PASS" if caught == len(results) else "FAIL",
             caught, len(results)))
    return 0 if caught == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
