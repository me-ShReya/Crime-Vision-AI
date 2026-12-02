"""Seed three demo cases with genuine pipeline outputs.

Nothing here is a canned JSON fixture: every result is produced by running the
real pipeline on the files in ``backend/fixtures``. That is what makes the demo
survive a sceptical examiner asking "is this live?".

    backend\\.venv\\Scripts\\python.exe backend\\scripts\\seed.py
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\seed.py --no-analyze
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app import storage, worker  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.models import AnalysisJob, AnalysisResult, Case, Evidence, User  # noqa: E402
from app.security import hash_password, sha256_file  # noqa: E402

MEDIA = BACKEND / "fixtures" / "media"
DNA = BACKEND / "fixtures" / "dna"

EXAMINER = ("Shreya", "examiner@crimevision.local", "Demo#2026", "EXAMINER")
ADMIN = ("R. Okafor", "admin@crimevision.local", "Demo#2026", "ADMIN")

CASES = [
    {
        "case_number": "CR-2026-0141",
        "title": "ATM vestibule incident",
        "summary": (
            "Overnight damage at a bank ATM vestibule. Two stills and one "
            "camera excerpt were recovered from the branch system."
        ),
        "status": "UNDER_REVIEW",
        "evidence": [
            ("atm_suspect_01.jpg", MEDIA / "gan_face.jpg", "IMAGE", ["image_verify"]),
            ("reference_portrait.jpg", MEDIA / "gan_face_variant.jpg", "IMAGE", []),
            ("vestibule_camera.mp4", MEDIA / "lobby.mp4", "VIDEO", ["video_scan"]),
        ],
        "pairs": [("atm_suspect_01.jpg", "reference_portrait.jpg", "face_match")],
    },
    {
        "case_number": "CR-2026-0142",
        "title": "Intercepted call",
        "summary": (
            "Audio excerpt supplied by a witness, accompanied by a profile "
            "image circulating on social media."
        ),
        "status": "OPEN",
        "evidence": [
            ("intercepted_call.wav", MEDIA / "interview.wav", "AUDIO", ["audio_scan"]),
            ("caller_profile.jpg", MEDIA / "gan_face_b.jpg", "IMAGE", ["image_verify"]),
        ],
        "pairs": [],
    },
    {
        "case_number": "CR-2026-0143",
        "title": "Trace sample",
        "summary": (
            "Synthetic genotype file used to exercise the pigmentation screen. "
            "Contains no real genetic data."
        ),
        "status": "OPEN",
        "evidence": [
            ("trace_profile.csv", DNA / "profile_light.csv", "DNA", ["genetic_screen"]),
        ],
        "pairs": [],
    },
]


def ensure_user(db, name: str, email: str, password: str, role: str) -> User:
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is None:
        user = User(
            name=name, email=email, password_hash=hash_password(password), role=role
        )
        db.add(user)
        db.flush()
        print(f"  user    {email} ({role})")
    elif user.name != name:
        user.name = name
        db.flush()
        print(f"  user    {email} renamed to {name}")
    return user


def ensure_case(db, spec: dict, lead: User) -> Case:
    case = (
        db.query(Case).filter(Case.case_number == spec["case_number"]).one_or_none()
    )
    if case is not None:
        print(f"  exists  {case.case_number}")
        return case
    case = Case(
        case_number=spec["case_number"],
        title=spec["title"],
        summary=spec["summary"],
        status=spec["status"],
        lead_officer_id=lead.id,
    )
    db.add(case)
    db.flush()
    print(f"  case    {case.case_number} — {case.title}")
    return case


def ensure_evidence(db, case: Case, filename: str, source: Path, modality: str, user: User) -> Evidence:
    if not source.exists():
        raise FileNotFoundError(
            f"{source} is missing; run backend/scripts/make_fixtures.py first"
        )
    digest = sha256_file(source)
    existing = (
        db.query(Evidence)
        .filter(Evidence.case_id == case.id)
        .filter(Evidence.sha256_hash == digest)
        .one_or_none()
    )
    if existing is not None:
        print(f"  exists  {filename}")
        return existing

    mime = {
        "IMAGE": "image/jpeg",
        "VIDEO": "video/mp4",
        "AUDIO": "audio/wav",
        "DNA": "text/csv",
    }[modality]

    with tempfile.NamedTemporaryFile(delete=False, suffix=".seed") as handle:
        temp_path = Path(handle.name)
    shutil.copyfile(source, temp_path)
    stored = storage.store_original(temp_path, digest, mime)

    item = Evidence(
        case_id=case.id,
        modality=modality,
        original_filename=filename,
        stored_path=storage.relative_to_vault(stored),
        mime_type=mime,
        file_size=source.stat().st_size,
        sha256_hash=digest,
        uploaded_by=user.id,
    )
    db.add(item)
    db.flush()
    print(f"  file    {filename} ({modality}, {source.stat().st_size // 1024} KB)")
    return item


def ensure_job(db, case: Case, evidence: Evidence, module: str, pair_id: int | None = None) -> AnalysisJob | None:
    done = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.evidence_id == evidence.id)
        .filter(AnalysisResult.module_name == module)
        .first()
    )
    if done is not None:
        print(f"  exists  result {module} for {evidence.original_filename}")
        return None

    import json

    job = AnalysisJob(
        case_id=case.id,
        evidence_id=evidence.id,
        module_name=module,
        status="QUEUED",
        params_json=json.dumps({"pair_evidence_id": pair_id} if pair_id else {}),
    )
    db.add(job)
    db.flush()
    return job


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed demo data")
    parser.add_argument(
        "--no-analyze",
        action="store_true",
        help="create cases and evidence only, without running pipelines",
    )
    args = parser.parse_args()

    init_db()
    jobs: list[tuple[int, str]] = []

    with SessionLocal() as db:
        print("users")
        examiner = ensure_user(db, *EXAMINER)
        ensure_user(db, *ADMIN)
        db.commit()

        for spec in CASES:
            print(f"\n{spec['case_number']}")
            case = ensure_case(db, spec, examiner)
            db.commit()

            items: dict[str, Evidence] = {}
            for filename, source, modality, modules in spec["evidence"]:
                items[filename] = ensure_evidence(db, case, filename, source, modality, examiner)
                for module in modules:
                    job = ensure_job(db, case, items[filename], module)
                    if job is not None:
                        jobs.append((job.id, module))
            db.commit()

            for left, right, module in spec.get("pairs", []):
                job = ensure_job(db, case, items[left], module, pair_id=items[right].id)
                if job is not None:
                    jobs.append((job.id, module))
            db.commit()

    if args.no_analyze or not jobs:
        print("\nseeded without analysis")
        return 0

    print(f"\nrunning {len(jobs)} pipeline(s) — first run loads models, expect a minute")
    for job_id, module in jobs:
        print(f"  running {module} (job {job_id}) ...", flush=True)
        worker.run_now(job_id)
        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            result = (
                db.query(AnalysisResult)
                .filter(AnalysisResult.job_id == job_id)
                .one_or_none()
            )
            if job and job.status == "DONE" and result:
                print(f"    -> {result.prediction_label} (confidence {result.confidence})")
            else:
                print(f"    -> FAILED: {job.error if job else 'job disappeared'}")

    print("\nseeded. credentials:")
    print(f"  {EXAMINER[1]} / {EXAMINER[2]}  (examiner)")
    print(f"  {ADMIN[1]} / {ADMIN[2]}  (admin)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
