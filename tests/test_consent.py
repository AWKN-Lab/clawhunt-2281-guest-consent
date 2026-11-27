"""Tests for S5-IP-005: guest consent registration and interception of
unauthorised recordings before AI processing.

All names, document numbers and file keys are fictitious test data.
"Today" is injected (2026-11-28) so expiry tests never depend on the
wall clock. AC1–AC4 map one-to-one onto the platform acceptance criteria.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from src import api
from src.store import Store

TODAY = date(2026, 11, 28)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)
NEXT_MONTH = TODAY + timedelta(days=30)

GUESTS_LIVE = ["嘉宾甲", "嘉宾乙", "嘉宾丙"]


def payload(guest, scopes=("voice", "portrait", "episode", "clips"),
            valid_from=TODAY - timedelta(days=10), valid_until=NEXT_MONTH,
            doc_no="DOC-TEST-001", attachment_key="consents/doc-001.pdf",
            size=1024, content=None, actual_size=None):
    data = {
        "guest_display_name": guest,
        "consent_doc_no": doc_no,
        "scopes": list(scopes),
        "valid_from": valid_from,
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


@pytest.fixture
def store():
    return Store()


def add(store, project_id, guest, **kw):
    status, body = api.post_consent(store, project_id, payload(guest, **kw), TODAY)
    assert status == 201, body
    return body


def live_project(store):
    return store.create_project("live", GUESTS_LIVE)


# --- AC1: live project, 3 guests, only 2 consents -> 409, missing lists 3rd ---

def test_ac1_live_3_guests_2_consents_process_409_missing_third(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲")
    add(store, project.id, "嘉宾乙")
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409
    names = [m["guest_display_name"] for m in body["missing"]]
    assert names == ["嘉宾丙"]
    assert body["missing"][0]["missing"] == ["valid_consent"]


def test_ac1_live_all_3_consents_process_200(store):
    project = live_project(store)
    for guest in GUESTS_LIVE:
        add(store, project.id, guest)
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 200
    assert body["consent_status"] == "complete"


# --- AC2: scopes without clips -> clip generation refused ---

def test_ac2_scopes_without_clips_clip_generation_refused(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲",
        scopes=("voice", "portrait", "episode"))
    status, body = api.generate_clips(store, project.id, "嘉宾甲", TODAY)
    assert status == 403
    assert body["error"] == "scope_not_granted"
    assert body["scope"] == "clips"


def test_ac2_scopes_with_clips_clip_generation_allowed(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲")
    status, body = api.generate_clips(store, project.id, "嘉宾甲", TODAY)
    assert status == 200
    assert body["action"] == "clips"


# --- AC3: valid_until yesterday does not count as valid ---

def test_ac3_valid_until_yesterday_not_valid(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲", valid_until=YESTERDAY)
    add(store, project.id, "嘉宾乙")
    add(store, project.id, "嘉宾丙")
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409
    names = [m["guest_display_name"] for m in body["missing"]]
    assert names == ["嘉宾甲"]


def test_ac3_valid_until_today_is_valid(store):
    project = store.create_project("talk", ["嘉宾甲"])
    add(store, project.id, "嘉宾甲", valid_until=TODAY)
    status, _ = api.process_project(store, project.id, TODAY)
    assert status == 200


def test_ac3_valid_from_tomorrow_not_yet_valid(store):
    project = store.create_project("talk", ["嘉宾甲"])
    add(store, project.id, "嘉宾甲", valid_from=TOMORROW,
        valid_until=NEXT_MONTH)
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409


# --- AC4: consent_status changes correctly on add/delete (3 cases) ---

def test_ac4_status_three_cases_on_add_and_delete(store):
    project = live_project(store)
    assert project.consent_status == "missing"
    # case 1: add first consent -> missing -> partial (live, 1 of 3)
    first = add(store, project.id, "嘉宾甲")
    assert project.consent_status == "partial"
    # case 2: add the rest -> partial -> complete
    add(store, project.id, "嘉宾乙")
    add(store, project.id, "嘉宾丙")
    assert project.consent_status == "complete"
    # case 3: delete one -> complete -> partial
    status, body = api.delete_consent(store, project.id, first["id"], TODAY)
    assert status == 200
    assert body["consent_status"] == "partial"
    assert project.consent_status == "partial"


def test_ac4_talk_status_missing_to_complete_and_back(store):
    project = store.create_project("talk", ["嘉宾甲"])
    assert project.consent_status == "missing"
    consent = add(store, project.id, "嘉宾甲")
    assert project.consent_status == "complete"
    api.delete_consent(store, project.id, consent["id"], TODAY)
    assert project.consent_status == "missing"


# --- talk / lecture need at least 1 valid consent ---

@pytest.mark.parametrize("kind", ["talk", "lecture"])
def test_talk_and_lecture_need_one_valid_consent(store, kind):
    project = store.create_project(kind, ["嘉宾甲", "嘉宾乙"])
    status, _ = api.process_project(store, project.id, TODAY)
    assert status == 409
    add(store, project.id, "嘉宾乙")
    status, _ = api.process_project(store, project.id, TODAY)
    assert status == 200


def test_process_unknown_project_404(store):
    status, body = api.process_project(store, "proj-nope", TODAY)
    assert status == 404


# --- episode scope gates programme-intro generation ---

def test_episode_scope_missing_intro_refused(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲", scopes=("voice", "clips"))
    status, body = api.generate_intro(store, project.id, "嘉宾甲", TODAY)
    assert status == 403
    assert body["scope"] == "episode"


def test_episode_scope_present_intro_allowed(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲")
    status, _ = api.generate_intro(store, project.id, "嘉宾甲", TODAY)
    assert status == 200


def test_generation_without_any_consent_409(store):
    project = live_project(store)
    status, body = api.generate_clips(store, project.id, "嘉宾甲", TODAY)
    assert status == 409
    assert body["error"] == "consent_missing"


def test_generation_with_expired_consent_409(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲", valid_until=YESTERDAY)
    status, body = api.generate_clips(store, project.id, "嘉宾甲", TODAY)
    assert status == 409
    assert body["error"] == "consent_not_valid"


# --- one consent per guest per project ---

def test_duplicate_consent_for_same_guest_409(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲")
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲"), TODAY)
    assert status == 409
    assert "duplicate_consent_for_guest" in body["error"]


def test_same_guest_name_in_another_project_allowed(store):
    p1 = live_project(store)
    p2 = store.create_project("talk", ["嘉宾甲"])
    add(store, p1.id, "嘉宾甲")
    status, _ = api.post_consent(store, p2.id, payload("嘉宾甲"), TODAY)
    assert status == 201


# --- validation: scopes, dates, attachment ---

def test_unknown_scope_400(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲", scopes=("voice", "telepathy")),
        TODAY)
    assert status == 400
    assert "unknown_scope" in body["error"]


def test_valid_from_after_valid_until_400(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", valid_from=NEXT_MONTH, valid_until=TODAY), TODAY)
    assert status == 400


@pytest.mark.parametrize("key", ["consents/doc-001.pdf", "consents/doc-001.JPG",
                                 "consents/doc-001.png", "consents/doc-001.PDF"])
def test_attachment_types_allowed(store, key):
    project = live_project(store)
    status, _ = api.post_consent(
        store, project.id, payload("嘉宾甲", attachment_key=key), TODAY)
    assert status == 201


@pytest.mark.parametrize("key", ["consents/doc-001.txt", "consents/doc-001.exe",
                                 "consents/doc-001", "consents/doc-001.gif"])
def test_attachment_types_rejected(store, key):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲", attachment_key=key), TODAY)
    assert status == 400
    assert "attachment_type_not_allowed" in body["error"]


def test_attachment_exactly_10mb_allowed(store):
    project = live_project(store)
    status, _ = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=10 * 1024 * 1024), TODAY)
    assert status == 201


def test_attachment_over_10mb_rejected(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=10 * 1024 * 1024 + 1), TODAY)
    assert status == 400
    assert "attachment_too_large" in body["error"]


# --- CRUD: get / delete ---

def test_get_consents_lists_added(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲")
    add(store, project.id, "嘉宾乙")
    status, body = api.get_consents(store, project.id)
    assert status == 200
    assert [c["guest_display_name"] for c in body] == ["嘉宾甲", "嘉宾乙"]
    assert body[0]["scopes"] == ["clips", "episode", "portrait", "voice"]


def test_get_consents_unknown_project_404(store):
    status, _ = api.get_consents(store, "proj-nope")
    assert status == 404


def test_delete_unknown_consent_404(store):
    project = live_project(store)
    status, _ = api.delete_consent(store, project.id, "c-9999", TODAY)
    assert status == 404


def test_post_consent_unknown_project_404(store):
    status, _ = api.post_consent(store, "proj-nope", payload("嘉宾甲"), TODAY)
    assert status == 404


# --- M4: registration limited to the project guest list ---

def test_m4_guest_not_in_project_list_rejected(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("路人甲"), TODAY)
    assert status == 400
    assert "guest_not_in_project" in body["error"]
    assert "路人甲" in body["error"]


def test_m4_guest_in_project_list_accepted(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲"), TODAY)
    assert status == 201
    assert body["guest_display_name"] == "嘉宾甲"


# --- M5: processing needs a non-empty scope set containing "voice";
# --- live projects with an empty guest list never pass ---

def test_m5_empty_scopes_process_refused(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲", scopes=())
    add(store, project.id, "嘉宾乙")
    add(store, project.id, "嘉宾丙")
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409
    names = [m["guest_display_name"] for m in body["missing"]]
    assert names == ["嘉宾甲"]


def test_m5_scopes_without_voice_process_refused(store):
    project = live_project(store)
    add(store, project.id, "嘉宾甲",
        scopes=("portrait", "episode", "clips"))
    add(store, project.id, "嘉宾乙")
    add(store, project.id, "嘉宾丙")
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409
    names = [m["guest_display_name"] for m in body["missing"]]
    assert names == ["嘉宾甲"]


def test_m5_live_empty_guest_list_process_refused(store):
    project = store.create_project("live", [])
    status, body = api.process_project(store, project.id, TODAY)
    assert status == 409
    assert body["missing"][0]["reason"] == "live_guest_list_empty"


# --- M6: status recomputed on read, so natural expiry shows at once ---

def test_m6_status_recomputed_on_read_after_expiry(store):
    project = store.create_project("talk", ["嘉宾甲"])
    add(store, project.id, "嘉宾甲", valid_until=TODAY)
    assert project.consent_status == "complete"
    # No add/delete happens; "today" simply moves past valid_until.
    status, body = api.process_project(store, project.id, TOMORROW)
    assert status == 409
    assert body["consent_status"] == "missing"
    assert project.consent_status == "missing"


# --- M7: declared size must match the actual bytes supplied ---

def test_m7_attachment_declared_size_mismatch_rejected(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=1024, content=b"x" * 2048), TODAY)
    assert status == 400
    assert "attachment_size_mismatch" in body["error"]


def test_m7_attachment_declared_size_matches_actual_allowed(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=2048, content=b"x" * 2048), TODAY)
    assert status == 201
    assert body["attachment_size_bytes"] == 2048


def test_m7_attachment_actual_size_field_mismatch_rejected(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=1024, actual_size=2048), TODAY)
    assert status == 400
    assert "attachment_size_mismatch" in body["error"]


# --- M14: declared size and actual length must be plain integers;
# --- when no actual bytes/length are supplied, only the declared
# --- size is checked (declared-only check boundary) ---

@pytest.mark.parametrize("bad_size", [
    True, False, 1024.5, 1024.0, "1024", None, [1024],
])
def test_m14_declared_size_non_integer_rejected(store, bad_size):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲", size=bad_size), TODAY)
    assert status == 400
    assert "attachment_size_type_invalid" in body["error"]


@pytest.mark.parametrize("bad_actual", [True, "2048", 2048.0, [2048]])
def test_m14_actual_size_non_integer_rejected(store, bad_actual):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=2048, actual_size=bad_actual), TODAY)
    assert status == 400
    assert "attachment_size_type_invalid" in body["error"]


def test_m14_actual_size_none_explicitly_supplied_rejected(store):
    project = live_project(store)
    data = payload("嘉宾甲", size=2048)
    data["attachment_actual_size_bytes"] = None
    status, body = api.post_consent(store, project.id, data, TODAY)
    assert status == 400
    assert "attachment_size_type_invalid" in body["error"]


def test_m14_missing_actual_bytes_declared_only_check_allowed(store):
    # No attachment_content and no attachment_actual_size_bytes:
    # only the declared size is checked (extension + integer + 10MB),
    # and a legal declared size passes.
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id, payload("嘉宾甲", size=1024), TODAY)
    assert status == 201
    assert body["attachment_size_bytes"] == 1024


def test_m14_declared_size_matches_actual_length_allowed(store):
    project = live_project(store)
    status, body = api.post_consent(
        store, project.id,
        payload("嘉宾甲", size=2048, actual_size=2048), TODAY)
    assert status == 201
    assert body["attachment_size_bytes"] == 2048


def test_m14_missing_actual_bytes_boundary_documented():
    # The declared-only boundary must be stated in both docs, in the
    # exact wording the proposal quotes.
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    sentence = ("实际字节缺失时仅执行声明大小检查，"
                "不验证真实文件头与实际存储字节数；"
                "生产以可信对象存储元数据为准")
    for doc in (root / "README.md", root / "data" / "consent_rules.md"):
        assert sentence in doc.read_text(encoding="utf-8"), doc
