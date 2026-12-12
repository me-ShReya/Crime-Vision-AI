# Crime Vision AI

Offline, CPU-only forensic **decision support** across five evidence modalities
(image, video, audio, DNA, pasted text) and twelve registered analysis modules.
The core set covers image verification, 1:1 facial comparison, surveillance
video, audio, and a genetic pigmentation screen; the extended set adds local
scene captions, a coarse 3D layout sketch, pasted-note review, case-wide timeline
and multimodal fusion, plus grounded case chat, frame-oriented CCTV analysis and
configurable worker scaling. Every output is an investigative lead for a
qualified examiner " not a verdict, not an identification, not admissible by
itself.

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

Login: `examiner@crimevision.local` / `Demo#2026`.

## Verification

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q                         # 86 tests, no model loads
cd ..
.\backend\.venv\Scripts\python.exe backend\scripts\validate_models.py  # 8 checkpoints + polarity (downloads once)
.\backend\.venv\Scripts\python.exe backend\scripts\smoke_test.py # 13 real module runs + PDF, ~207 s
docker compose config --quiet                                   # distributed stack syntax
```

Run `pytest` from `backend/` so its isolated scratch-database bootstrap is
applied before application imports.

`model_validation.json` and `deepfake_selection.json` in `backend/weights/` are the
measurement record. `DECISIONS.md` explains every model choice and rejection.
The gate provisions BLIP (`Salesforce/blip-image-captioning-base`, BSD-3-Clause)
and Qwen (`Qwen/Qwen2.5-0.5B-Instruct`, Apache-2.0) into `backend/weights/hf/`
once; inference always loads with `local_files_only=True` and never calls a
hosted service.

## Measured CPU latency

| Operation | Measured |
|---|---:|
| SCRFD detect (1024) | 792 ms |
| Synthetic-image classify | 334 ms median |
| YOLOv8n inference (640) | 975 ms |
| Whisper `base` int8, 17.7 s speech | 4.12 s |
| 41-marker genotype score | < 20 ms |
| First BLIP caption (cold checkpoint load) | 13.2 s |
| First grounded Qwen answer (cold checkpoint load) | 10.2 s |
| `scene_describe` on an 8-frame video sample (warm) | 25.2 s |
| `text_scan` on a 200-word note (cold) | 19.5 s |
| `evidence_fusion` brief over 20 indexed events | 43.5 s |

No GPU is used or claimed. The classifier is
`CodyNeo/glass_fine_tuned_deepfake_detection`, chosen at 4/4 on the fixture set.
Latencies are from this CPU in a cold process unless marked warm; see
`backend/weights/model_validation.json` for the raw measurements.

## Integrity

- Originals are immutable and SHA-256 hashed on ingest; duplicates are rejected.
- Derived artifacts live under `backend/evidence_vault/artifacts/`, separate
  from `originals/`.
- The audit trail is append-only at the database trigger level.
- PDF dossiers are **hash-stamped**, not digitally signed.
- CCTV frames analysed through `/api/cctv/frames` or `/api/ws/cctv/{case_id}`
  are transient. Only derived event metadata and the frame SHA-256 are written;
  the frame itself is never stored as evidence.
- No **case evidence** fixture contains a real person's face. Both face
  fixtures are visually verified StyleGAN portraits; speech is SAPI-synthesised;
  DNA is fabricated. The only real biometric data in the project is the opt-in
  enrollment under `backend/identity/`, which is never case evidence.

## Scope

Implemented: JWT/role auth, case/evidence custody, twelve registered analysis
modules, a bounded worker pool with per-model locks and restart recovery,
human review controls, an append-only audit table, and a ReportLab dossier.
The opt-in demo identity module adds face/voice 1:1 verification when an
enrollment exists.

Extended capabilities (all offline, all decision support):

| Capability | Implementation | Honest limitation |
|---|---|---|
| Action and motion cues | Optical-flow motion scores plus object co-occurrence on sampled frames | Heuristic cues, not action recognition or intent assessment |
| Scene description | Local BLIP image captions (Salesforce/blip-image-captioning-base, local) for images and 8 sampled video frames | English-only; can omit or hallucinate detail |
| Coarse 3D layout | YOLO detections projected onto a ground plane from an assumed camera | Heuristic, not photogrammetry or measurement |
| Pasted text | Immutable DOC ingest + local Qwen summary and pattern extraction | Rules are strongest for Latin script; no person is identified |
| Case timeline | Ordering of completed case results with 5 s proximity links | Proximity is a lead, not proof of a relationship |
| Evidence fusion | Cross-modal link matrix with a local grounded brief | Never merges identities or infers causation |
| Case chat | Qwen answers grounded in stored case results only | No retrieval beyond this case, no internet |
| CCTV | Base64 frames via REST, bounded fast batches, or a token-authenticated WebSocket | Frame-oriented, not continuous server-side capture |
| Scaling | Postgres custody, Redis Stream notifications, atomic job claims, replicaable API/worker/stream services | CPU-only; model latency still limits throughput |

Deliberately absent: GPU inference, cloud LLM calls, 1:N face search, galleries,
watchlists, real criminal-record lookup, continuous camera capture, and
replay-mode fake results. An offline dataset drop zone and validator exist at
`backend/datasets/` " see that folder's README.

The default `python`/SQLite path remains a single-machine deployment. For a
multi-replica deployment, use `docker compose up -d --build` (see
`DEPLOYMENT.md`). An Nginx gateway is the only host-port listener, so replicas
can be scaled without port conflicts. API and stream replicas are stateless;
worker replicas claim
jobs with `FOR UPDATE SKIP LOCKED` from Postgres, so jobs are durable and are
not run twice. Set `CV_WORKER_THREADS` per worker replica and inspect
`GET /api/system/deployment` for mode, broker, database, and queue depth.

A **research-only CPU trainer** was later added for the video module. It runs
alongside the unchanged COCO detector and must pass a held-out gate before its
checkpoint becomes active. On 64 held-out images the 416 px training baseline
measured **mAP50 0.6583** (mAP50-95 0.502) against a 0.40 minimum. Deployment
uses 512 px with test-time augmentation, which measured **mAP50 0.7097**
(mAP50-95 0.5302) on the same split at ~132 ms/frame on CPU. Its training images
have unverified licence and consent, so they are never used as demo fixtures
and the resulting detections are labelled
`trained:...research-only-unverified`, not validated.
The other four core modules remain inference-only from pretrained checkpoints
or heuristics.

An **opt-in enrolled identity** flow was also added for a consenting demo
participant: face and voice are compared 1:1 against one set of reference
embeddings, and a clearly-labelled self-declared profile is released only when
verification succeeds. There is no gallery or 1:N search. See
`backend/identity/README.md`.

Multilingual handling is explicit rather than claimed as uniform: Whisper
auto-detects speech language and accepts `language` / `translate` analysis
parameters, Qwen covers 29+ languages for grounded chat and text summaries,
and BLIP image captions (Salesforce/blip-image-captioning-base, local) are English-only. The deterministic pattern extractors are
strongest for Latin script and report a script hint instead of pretending to
have identified a language.

See `BLUEPRINT.md` for the authoritative, evaluator-friendly specification and
`Crime-Vision-AI-Documentation.pdf` for the print-ready Explained edition.
