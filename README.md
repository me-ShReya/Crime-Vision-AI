# Crime Vision AI

Offline, CPU-only forensic **decision support** across five modalities: image
verification, 1:1 facial comparison, surveillance video, audio, and a genetic
pigmentation screen. Every output is an investigative lead for a qualified
examiner — not a verdict, not an identification, not admissible by itself.

## Quick start (Windows)

The system `python` is a Store stub; use the project venv.

```powershell
# backend
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# frontend (development; Vite proxies /api)
$env:PATH = "C:\Users\USER\AppData\Local\nodejs-portable\node-v26.13.1-win-x64;$env:PATH"
cd frontend
npm.cmd run dev
```

For a single-port build, `npm.cmd run build` writes `frontend/dist`, which
FastAPI serves at `/` with an `index.html` fallback for client-side routes.

Seed three demo cases with **real** pipeline output:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\seed.py
```

Login: `examiner@crimevision.local` / `Demo#2026` (or `admin@crimevision.local`).

## Verification

```powershell
.\backend\.venv\Scripts\python.exe -m pytest                    # 58 tests, no model loads
.\backend\.venv\Scripts\python.exe backend\scripts\day0_gate.py # all five checkpoints + polarity
.\backend\.venv\Scripts\python.exe backend\scripts\smoke_test.py # 5 real pipelines + PDF, ~68 s
```

`day0_gate.json` and `deepfake_selection.json` in `backend/weights/` are the
measurement record. `DECISIONS.md` explains every model choice and rejection.

## Measured CPU latency

| Operation | Measured |
|---|---:|
| SCRFD detect (1024²) | 792 ms |
| Synthetic-image classify | 334 ms median |
| YOLOv8n inference (640) | 975 ms |
| Whisper `base` int8, 17.7 s speech | 4.12 s |
| 41-marker genotype score | < 20 ms |
| First `image_verify` call (cold checkpoint load) | 44.3 s |

No GPU is used or claimed. The classifier is
`CodyNeo/glass_fine_tuned_deepfake_detection`, chosen at 4/4 on the fixture set.

## Integrity

- Originals are immutable and SHA-256 hashed on ingest; duplicates are rejected.
- Derived artifacts live under `backend/evidence_vault/artifacts/`, separate
  from `originals/`.
- The audit trail is append-only at the database trigger level.
- PDF dossiers are **hash-stamped**, not digitally signed.
- No demo image contains a real person's face. Both face fixtures are visually
  verified StyleGAN portraits; speech is SAPI-synthesised; DNA is fabricated.

## Scope

Implemented: JWT/role auth, case/evidence custody, five analysis modules,
job queue with restart recovery, human review controls, audit table, and a
ReportLab dossier.

Deliberately absent from the MVP: GPU inference, cloud APIs, model training,
1:N face search, firearms/weapon classification, Docker, and replay-mode fake
results. An offline dataset drop zone and validator now exist at
`backend/datasets/` — see that folder's README — but no trainer is wired into
the running application yet.

See `BLUEPRINT.md` for the authoritative specification and
`Crime-Vision-AI-Blueprint-v2.0.pdf` for the print-ready edition.
