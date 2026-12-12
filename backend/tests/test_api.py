"""End-to-end API behaviour over HTTP, against a scratch database.

The inference queue is stubbed out in ``conftest``: these tests are about
custody rules, not about model accuracy, and a suite that loads torch to
assert a 401 would be unusable.

What is asserted here is the part an examiner would care about:
    - authentication is required and failures are indistinguishable
    - the SHA-256 is computed server-side and cannot be overwritten
    - a duplicate original is refused rather than silently stored twice
    - every state change lands in the append-only audit trail
    - a closed case refuses new analysis
"""

from __future__ import annotations

import json

from conftest import ADMIN_EMAIL, EXAMINER_EMAIL, IMAGE_FIXTURE, PASSWORD


def test_health_is_public(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in ("ok", "degraded")
    assert body["database"] is True


def test_login_rejects_bad_password(client) -> None:
    response = client.post(
        "/api/auth/login", json={"email": EXAMINER_EMAIL, "password": "nope"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_login_hides_whether_the_account_exists(client) -> None:
    unknown = client.post(
        "/api/auth/login", json={"email": "ghost@test.local", "password": PASSWORD}
    )
    wrong = client.post(
        "/api/auth/login", json={"email": EXAMINER_EMAIL, "password": "wrong"}
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]


def test_me_requires_a_token(client) -> None:
    assert client.get("/api/auth/me").status_code == 401


def test_me_returns_the_caller(client, examiner) -> None:
    response = client.get("/api/auth/me", headers=examiner)
    assert response.status_code == 200
    assert response.json()["email"] == EXAMINER_EMAIL


def test_admin_login_works(client) -> None:
    response = client.post(
        "/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "ADMIN"


def create_case(client, headers, title="Vestibule damage") -> dict:
    response = client.post(
        "/api/cases", json={"title": title, "summary": "Synthetic test case"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload(client, headers, case_id: int, path=IMAGE_FIXTURE) -> dict:
    with path.open("rb") as handle:
        response = client.post(
            f"/api/cases/{case_id}/evidence",
            files={"file": (path.name, handle, "image/jpeg")},
            headers=headers,
        )
    return response


def test_case_number_is_generated(client, examiner) -> None:
    case = create_case(client, examiner)
    assert case["case_number"].startswith("CR-")
    assert case["status"] == "OPEN"
    assert case["evidence_count"] == 0


def test_upload_records_a_server_side_hash(client, examiner) -> None:
    from app.security import sha256_file

    case = create_case(client, examiner)
    response = upload(client, examiner, case["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["sha256_hash"] == sha256_file(IMAGE_FIXTURE)
    assert body["modality"] == "IMAGE"
    assert body["original_filename"] == IMAGE_FIXTURE.name


def test_duplicate_original_is_refused(client, examiner) -> None:
    case = create_case(client, examiner)
    assert upload(client, examiner, case["id"]).status_code == 201
    again = upload(client, examiner, case["id"])
    assert again.status_code == 409
    assert "already uploaded" in again.json()["detail"]


def test_verify_reports_match(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.get(f"/api/evidence/{evidence['id']}/verify", headers=examiner)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "MATCH"
    assert body["actual_sha256"] == body["expected_sha256"]


def test_original_streams_back_unchanged(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.get(f"/api/evidence/{evidence['id']}/file", headers=examiner)
    assert response.status_code == 200
    assert response.content == IMAGE_FIXTURE.read_bytes()


def test_upload_without_a_token_is_refused(client, examiner) -> None:
    case = create_case(client, examiner)
    response = upload(client, {}, case["id"])
    assert response.status_code == 401


def test_audit_trail_records_custody_events(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    client.get(f"/api/evidence/{evidence['id']}/verify", headers=examiner)

    response = client.get(f"/api/cases/{case['id']}/audit", headers=examiner)
    assert response.status_code == 200
    actions = [entry["action"] for entry in response.json()]
    assert "case.created" in actions
    assert "evidence.uploaded" in actions
    assert "evidence.verified" in actions


def test_audit_rows_are_append_only(db) -> None:
    from sqlalchemy import text

    # The trigger, not the API, is what makes the trail append-only. Try to
    # rewrite history directly and require the database to refuse.
    try:
        db.execute(text("UPDATE audit_logs SET action = 'tampered'"))
        db.commit()
        committed = True
    except Exception:  # noqa: BLE001 - the trigger is the assertion
        db.rollback()
        committed = False
    assert not committed, "audit_logs accepted an UPDATE"


def test_analysis_requires_a_pair_for_face_match(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["face_match"]},
        headers=examiner,
    )
    assert response.status_code == 422
    assert "pair_evidence_id" in response.json()["detail"]


def test_analysis_rejects_a_module_for_the_wrong_modality(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["audio_scan"]},
        headers=examiner,
    )
    assert response.status_code == 422


def test_system_modules_lists_identity_for_each_supported_modality(client, examiner) -> None:
    response = client.get("/api/system/modules", headers=examiner)
    assert response.status_code == 200
    entries = response.json()["modules"]
    identity = [item for item in entries if item["name"] == "identity_match"]
    assert {item["modality"] for item in identity} == {"IMAGE", "VIDEO", "AUDIO"}


def test_analysis_accepts_identity_for_image(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["identity_match"]},
        headers=examiner,
    )
    assert response.status_code == 202, response.text
    job_ids = response.json()["job_ids"]
    assert len(job_ids) == 1
    job = client.get(f"/api/jobs/{job_ids[0]}", headers=examiner).json()
    assert job["module_name"] == "identity_match"


def test_closed_case_refuses_new_analysis(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    closed = client.patch(
        f"/api/cases/{case['id']}", json={"status": "CLOSED"}, headers=examiner
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "CLOSED"

    response = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["image_verify"]},
        headers=examiner,
    )
    assert response.status_code == 409


def test_queueing_returns_job_ids_and_leaves_them_queued(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    response = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["image_verify"]},
        headers=examiner,
    )
    assert response.status_code == 202
    job_ids = response.json()["job_ids"]
    assert len(job_ids) == 1

    job = client.get(f"/api/jobs/{job_ids[0]}", headers=examiner).json()
    assert job["status"] == "QUEUED"
    assert job["module_name"] == "image_verify"


def test_repeat_request_reuses_the_running_job(client, examiner) -> None:
    case = create_case(client, examiner)
    evidence = upload(client, examiner, case["id"]).json()
    first = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["image_verify"]},
        headers=examiner,
    ).json()["job_ids"][0]
    second = client.post(
        "/api/analyze",
        json={"evidence_id": evidence["id"], "modules": ["image_verify"]},
        headers=examiner,
    ).json()["job_ids"][0]
    assert first == second


def test_report_requires_an_existing_case(client, examiner) -> None:
    assert client.post("/api/cases/999999/report", headers=examiner).status_code == 404


def test_report_path_traversal_is_refused(client, examiner) -> None:
    case = create_case(client, examiner)
    response = client.get(
        f"/api/cases/{case['id']}/report/..%2f..%2fsecret.pdf", headers=examiner
    )
    assert response.status_code in (400, 404)


def test_spa_deep_link_serves_index(client) -> None:
    # A hard refresh on a React route must not 404 once the frontend is built.
    response = client.get("/cases/123")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "root" in response.text


def test_missing_static_asset_still_404s(client) -> None:
    assert client.get("/assets/definitely-missing.js").status_code == 404


def test_model_inventory_is_declared_honestly(client, examiner) -> None:
    response = client.get("/api/system/models", headers=examiner)
    assert response.status_code == 200
    modules = {item["module"]: item for item in response.json()}
    assert set(modules) == {
        "image_verify",
        "face_match",
        "video_scan",
        "action_scan",
        "audio_scan",
        "genetic_screen",
        "identity_match",
        "scene_describe",
        "scene_3d",
        "text_scan",
        "forensic_timeline",
        "evidence_fusion",
    }
    assert modules["genetic_screen"]["provenance"] == "heuristic"
    assert modules["action_scan"]["provenance"] in {"heuristic; pretrained", "heuristic"}
    assert all(item["device"] == "cpu" for item in modules.values())
    assert "1:N" not in json.dumps(modules["face_match"]).replace("no 1:N", "")
