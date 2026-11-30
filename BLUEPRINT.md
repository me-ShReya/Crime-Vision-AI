# Crime Vision AI — Revised Architecture & 3-Day MVP Blueprint

**Version 2.0 — CPU-First, Single-Developer, 5/5 Modality Coverage**

| | |
|---|---|
| **Supersedes** | *Crime Vision AI — Project Plan & Architecture Blueprint* (v1, PDF) |
| **Constraints** | Solo developer · 3 days · CPU-only (no CUDA) · all 5 modalities required |
| **Budget** | 31 focused hours (3h pre-flight + 10h + 10h + 8h) |
| **Guiding principle** | Breadth of coverage, depth of governance, honesty of claims |

---

## 0. Why v2 exists — delta from v1

v1 is a sound platform design built on an assumption this project cannot satisfy: an NVIDIA GPU workstation. Every architectural decision downstream of that assumption has been re-derived.

| Area | v1 | v2 | Reason |
|---|---|---|---|
| Compute story | CUDA, `torch.cuda`, GPU LRU manager | CPU-only, single-threaded inference queue | No GPU available |
| Model lifecycle | LRU eviction + `empty_cache()` | Load once, keep resident (<600 MB total) | Models are small; eviction is pointless on CPU |
| Restoration | GFP-GAN v1.4 + Real-ESRGAN | **Removed** | 30–90 s/image on CPU; `basicsr` import is broken on modern torchvision |
| Deepfake model | Fine-tune ResNet-50 on 140K images | Pretrained checkpoint, inference only | CPU training is impossible |
| Face matching | 1:N over FAISS gallery | **1:1 verification** | No gallery exists in the schema; 1:N adds a subsystem for no demo value |
| DNA module | Train `GradientBoostingClassifier` on 41 SNPs | Published HIrisPlex-S coefficients | No public genotype→phenotype training set exists |
| Job execution | FastAPI `BackgroundTasks` | Explicit `analysis_jobs` table + single worker | BackgroundTasks dies on reload and blocks the worker pool |
| Map | Leaflet + OSM tiles | **Removed** (roadmap) | Not one of the 5 required modalities; tiles require network |
| LLM assistant | Groq (cloud) | **Removed** (roadmap, local Ollama only) | Contradicts the offline/local-first claim |
| PDF | ReportLab *or* WeasyPrint | ReportLab only | WeasyPrint needs GTK on Windows |
| Auth | 3 roles incl. admin approval | 2 roles (ADMIN, EXAMINER) | Approval workflow is 1.5h for no judging value |
| Demo | Live inference across all modules | Precomputed + one live hero path | CPU latency makes a live 5-module demo a dead-air risk |

**Net effect:** v1's 27-hour plan was ~1.5x optimistic on a GPU. On CPU it is not buildable. v2 is 31 hours and is.

### Claims that must be deleted from all submission material

- "GPU-Accelerated" / "NVIDIA GPU acceleration" — appears in the v1 title.
- "100% free" combined with Groq / Vercel / Cloudflare Tunnel — pick one story.
- "Signed PDF dossier" — there is no signing key; reports are **hash-stamped**, not signed.
- "Weapon detection" via YOLOv8 — COCO has **no `knife` and no firearm class**. Only `scissors` and `baseball bat` exist, and even those are reported as `OBJECT_OF_INTEREST`, never as a weapon.
- "Audio deepfake detection" via Whisper — Whisper transcribes. Deepfake screening is a **heuristic**, labeled as such.
- "Image deepfake detection" unqualified — the model screens for **synthetic-image artefacts** (StyleGAN portraits in the demo), not Photoshop splicing. ELA covers splicing separately.

---

## 1. Scope contract

### 1.1 The five required modalities

| # | Modality | What the MVP actually does | Honest label |
|---|---|---|---|
| 1 | Image verification | GAN-face screening + Error Level Analysis + EXIF check | "Synthetic-face and manipulation screening" |
| 2 | Facial comparison | 1:1 verification of two face images | "Biometric similarity — decision support" |
| 3 | Surveillance video | Keyframe sampling + object/person detection timeline | "Object detection over sampled frames" |
| 4 | Audio forensics | Speech transcription with timestamps + spectral anomaly screen | "Transcription and signal-anomaly screening" |
| 5 | Genetic screening | 41-locus HIrisPlex-S pigmentation probabilities from allele CSV | "Illustrative reimplementation — synthetic input only" |

**Post-MVP addition — `identity_match`:** an opt-in, consented demo flow that
compares uploaded face or voice against **one** enrolled participant by 1:1
cosine similarity and releases a self-declared demo profile only when every
applicable channel verifies. It is not a sixth forensic modality, not a
gallery, and not a real record lookup. See `backend/identity/README.md`.

### 1.2 Definition of done

The MVP is complete when **all** of the following are true:

- [ ] A case can be created, evidence uploaded, and its SHA-256 independently verified on disk.
- [ ] `GET /evidence/{id}/verify` returns `MATCH` for an untouched file and `MISMATCH` after one byte is changed.
- [ ] All five modules produce a persisted `analysis_results` row with a valid `metrics_json` envelope.
- [ ] Every result card renders in the UI with confidence, provenance, and a limitation note.
- [ ] An examiner can set `VERIFIED_LEAD` / `DISMISSED`, and the reviewer + timestamp are recorded.
- [ ] The audit log contains every upload, analysis, review, and export, and cannot be updated or deleted.
- [ ] A PDF dossier downloads containing evidence hashes, all results, review states, and disclaimers.
- [ ] Three seeded demo cases run end to end in `replay` mode with no network access.
- [ ] `README.md` contains the measured latency table and the limitations section.
- [ ] A backup screen recording of the full demo exists.

### 1.3 Explicit non-goals (protect the schedule)

1:N face gallery · FAISS · face restoration / super-resolution · video streaming or tracking · BLIP captioning · Three.js reconstruction · LLM chat assistant · Leaflet map · Docker · cloud deployment · real genetic data · multi-tenant isolation · real criminal-record lookup.

Two post-MVP exceptions were added deliberately, both offline and both
labelled as prototypes: a CPU-trained research-only weapon detector for the
video module, and a consented 1:1 enrolled-identity demo. Neither changes the
original five-module contract.

---

## 2. Design principles

1. **CPU-first, offline-first.** No network at runtime. No API keys. Every model is local and < 300 MB.
2. **Hash-first chain of custody.** SHA-256 computed on ingest, before parsing. Originals are immutable. Derived outputs never overwrite sources.
3. **Decision support, not verdict.** Every output is a lead. The examiner is the decision-maker, and the UI says so on every card.
4. **One interface per modality.** Every pipeline implements `run(ctx) -> ModuleResult`. The worker, API, UI, and report know nothing about model internals.
5. **Provenance is data, not prose.** Every result carries a machine-readable `model.provenance` field.
6. **Precompute for the demo, keep one live path.** Demo reliability is an engineering requirement, not a compromise.
7. **Pre-flight or perish.** No model download, dependency build, or weight discovery happens after Day 0.

---

## 3. System architecture

```
+-----------------------------------------------------------------------+
|  React 18 + Vite + Tailwind            localhost:5173                 |
|  Login | Case Dashboard | Case Workspace | Report View                |
+----------------------------+------------------------------------------+
                             |  JSON / multipart, JWT Bearer
+----------------------------v------------------------------------------+
|  FastAPI (uvicorn)                     localhost:8000                 |
|  routers: auth | cases | evidence | analyze | reports | system        |
|  security.py: JWT, RBAC, SHA-256, audit()                             |
+-------------+--------------------------------+------------------------+
              |                                |
+-------------v-------------+    +-------------v------------------------+
|  SQLite (WAL mode)        |    |  Inference Worker (exactly 1 thread) |
|  users, cases, evidence   |    |  queue -> module -> result row       |
|  analysis_jobs            |    |  per-module timeout, no GPU          |
|  analysis_results         |    |  models loaded once, kept resident   |
|  audit_logs               |    +-------------+------------------------+
+---------------------------+                  |
                          +--------------------v---------------------+
                          |  pipelines/                              |
                          |  face_detect (shared SCRFD)              |
                          |  image_verify | face_match | video_scan  |
                          |  audio_scan   | genetic_screen           |
                          +--------------------+---------------------+
                                               |
                          +--------------------v---------------------+
                          |  evidence_vault/                         |
                          |    originals/<sha2>/<sha256>.<ext>  ro   |
                          |    artifacts/<evidence_id>/...           |
                          +------------------------------------------+
```

### 3.1 Request flow (analysis)

```
POST /analyze {evidence_id, modules:[...]}
  -> create N analysis_jobs (QUEUED)
  -> enqueue job ids
  -> 202 {job_ids:[...]}

Worker: QUEUED -> RUNNING -> pipeline.run() -> analysis_results -> DONE
        (exception or timeout) -> FAILED + error text

UI: GET /jobs/{id} every 1000 ms until DONE|FAILED
```

### 3.2 Concurrency model

CPU inference is throughput-bound, not latency-bound. Parallelism makes every request slower and risks memory spikes.

- **One worker thread.** `queue.Queue(maxsize=8)`. A full queue returns `429`.
- **Per-module timeout** enforced by the worker (default 180 s; `video_scan` 300 s). On timeout: mark `FAILED`, log, continue.
- **Thread pinning:** set `OMP_NUM_THREADS` and `torch.set_num_threads()` to `max(1, cpu_count - 1)`.
- **No model eviction.** Total resident footprint is well under 1 GB, so lazy-load once and keep.
- **No `BackgroundTasks`.** Jobs are durable rows, so a restart does not orphan them. On startup, any `RUNNING` job older than the timeout is marked `FAILED` with `"interrupted"`.

### 3.3 Latency budget

Measured on Day 0; this table is a **deliverable**, not an estimate. Populate `actual_ms` and publish it in the README.

Measured with `backend/scripts/day0_gate.py` on Python 3.11.9 / AMD64 / Intel
Core i7-8650U-class CPU, 2026-11-29 (full record: `backend/weights/day0_gate.json`).
Cold-start load times are reported separately because they are paid once per
process, not per job.

| Module | Operation | Budget | Actual (Day 0) |
|---|---|---|---|
| `face_detect` | SCRFD detect on 1024×1024 | 600 ms | 792 ms |
| `image_verify` | detect + crop + classify + ELA | 1500 ms | ~1.3 s warm (792 ms detect + 334 ms classify); **44.3 s first call** (checkpoint load) |
| `face_match` | 2 × detect + embed + cosine | 2500 ms | ~1.7 s warm; 1.39 s in smoke test with cached detector |
| `video_scan` | 12 keyframes × YOLOv8n | 15000 ms | 975 ms per frame at 640; 3.65 s for the 5 s fixture |
| `audio_scan` | 120 s audio, faster-whisper base int8 | 30000 ms | 4.12 s for 17.7 s → ~28 s extrapolated; 17.1 s including cold load |
| `audio_scan` | spectrogram render | 500 ms | not isolated; well under budget |
| `genetic_screen` | 41-locus scoring | 100 ms | < 20 ms scoring; 750 ms including first-time matplotlib import |
| `report_pdf` | dossier generation | 2000 ms | 11,480-byte PDF from five live results in the smoke test |

**Cold start (once per process):** SCRFD + ArcFace 5.61 s, classifier processor
4.46 s + model 1.98 s, YOLOv8n 0.63 s, faster-whisper 3.93 s. All modules use
CPU execution providers only.

### 3.4 Model inventory

| Module | Model | Runtime | Size | Provenance |
|---|---|---|---|---|
| `face_detect` | SCRFD 10G (from buffalo_l) | onnxruntime CPU | ~16 MB | `insightface/buffalo_l` |
| `image_verify` | synthetic-image classifier | torch CPU | ~100 MB | `CodyNeo/glass_fine_tuned_deepfake_detection`, **selected by measurement** (4/4 fixtures) |
| `image_verify` | ELA | OpenCV, no model | — | `heuristic:ela` |
| `face_match` | ArcFace ResNet-50 (`w600k_r50`, from buffalo_l) | onnxruntime CPU | ~250 MB | `insightface/buffalo_l` |
| `video_scan` | YOLOv8n | ultralytics/onnxruntime CPU | ~12 MB | `ultralytics/yolov8n` |
| `audio_scan` | faster-whisper `base` int8 | CTranslate2 | ~75 MB | `Systran/faster-whisper-base` |
| `audio_scan` | spectral screen | NumPy/SciPy | — | `heuristic:spectral` |
| `genetic_screen` | additive effect-direction heuristic | NumPy | < 1 MB | `heuristic:hirisplex-effect-directions` — **not** the published coefficients |

**Total disk: ~0.5–0.8 GB.** No GPU. No cloud.

---

## 4. Tech stack (revised)

### 4.1 Backend

| Concern | Choice | Notes |
|---|---|---|
| Language | Python 3.11 | Prebuilt `insightface` cp311 wheel exists; broad wheel coverage |
| API | FastAPI + Uvicorn | `python-multipart` required for uploads |
| ORM/DB | SQLAlchemy 2.x + SQLite (WAL) | `check_same_thread=False`, one session per thread |
| Validation | Pydantic v2 | |
| Auth | **PyJWT** + **bcrypt** directly | Avoid `python-jose` (unmaintained) and `passlib` (breaks on bcrypt ≥ 4.1) |
| Vision | OpenCV (headless), Pillow, NumPy | |
| Face | `insightface` + `onnxruntime` (CPU) | **Never install `onnxruntime-gpu`** — it wins the provider race and fails |
| Deepfake | `torch` CPU + `torchvision` | Only model requiring torch; optional ONNX export later |
| Video | OpenCV decode + YOLOv8 ONNX | `ultralytics` used **once** on Day 0 for export only |
| Audio | `faster-whisper` (CTranslate2) | 5–8x faster than `openai-whisper` on CPU |
| PDF | `reportlab` | Platypus flowables |
| Tests | `pytest` + `httpx` | |

### 4.2 Frontend

React 18 · Vite · TypeScript · Tailwind · `lucide-react` · native `fetch` + a 30-line `usePolling` hook.

No state library. No component library. Vite dev proxy `/api -> localhost:8000` removes CORS entirely.

### 4.3 Package pinning

Do **not** invent version numbers. Install, verify, then freeze:

```bash
pip freeze > backend/requirements.lock.txt
npm ls --depth=0 > frontend/versions.txt
```

Known traps to pin deliberately:

```
numpy>=2.0,<2.8      # required by opencv 5.x and scipy 1.18; verified install
torch + torchvision  # matching CPU wheels; torch.cuda must be False
onnxruntime          # CPU build only, never onnxruntime-gpu
```

### 4.4 Windows-specific install path (Day 0, non-negotiable)

**Resolved on Day 0 (superseded warning).** Python 3.11 has a prebuilt
`insightface` wheel, so no Visual Studio Build Tools are needed. The verified
path is:

```powershell
# Python 3.11 venv, CPU only — 19/19 imports pass
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Do **not** use the system `python` (a Microsoft Store stub) and do not install
Python 3.15 — `onnxruntime` has no cp315 wheel. The old advice about a manual
Gourieff wheel or a DeepFace fallback applied only to Python versions without
a published wheel and is obsolete here.

---

## 5. Data model

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id            INTEGER PRIMARY KEY,
  name          TEXT    NOT NULL,
  email         TEXT    NOT NULL UNIQUE,
  password_hash TEXT    NOT NULL,
  role          TEXT    NOT NULL CHECK (role IN ('ADMIN','EXAMINER')),
  is_active     INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT    NOT NULL
);

CREATE TABLE cases (
  id              INTEGER PRIMARY KEY,
  case_number     TEXT    NOT NULL UNIQUE,
  title           TEXT    NOT NULL,
  summary         TEXT,
  status          TEXT    NOT NULL DEFAULT 'OPEN'
                          CHECK (status IN ('OPEN','UNDER_REVIEW','CLOSED')),
  lead_officer_id INTEGER REFERENCES users(id),
  created_at      TEXT    NOT NULL,
  closed_at       TEXT
);

CREATE TABLE evidence (
  id                INTEGER PRIMARY KEY,
  case_id           INTEGER NOT NULL REFERENCES cases(id),
  modality          TEXT    NOT NULL
                            CHECK (modality IN ('IMAGE','VIDEO','AUDIO','DNA','DOC')),
  original_filename TEXT    NOT NULL,
  stored_path       TEXT    NOT NULL,
  mime_type         TEXT    NOT NULL,
  file_size         INTEGER NOT NULL,
  sha256_hash       TEXT    NOT NULL,
  gps_lat           REAL,
  gps_lng           REAL,
  captured_at       TEXT,
  uploaded_by       INTEGER REFERENCES users(id),
  uploaded_at       TEXT    NOT NULL
);
CREATE INDEX idx_evidence_case ON evidence(case_id);
CREATE UNIQUE INDEX idx_evidence_case_hash ON evidence(case_id, sha256_hash);

CREATE TABLE analysis_jobs (
  id          INTEGER PRIMARY KEY,
  case_id     INTEGER NOT NULL REFERENCES cases(id),
  evidence_id INTEGER NOT NULL REFERENCES evidence(id),
  module_name TEXT    NOT NULL,
  status      TEXT    NOT NULL DEFAULT 'QUEUED'
                      CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
  error       TEXT,
  queued_at   TEXT    NOT NULL,
  started_at  TEXT,
  finished_at TEXT
);
CREATE INDEX idx_jobs_status ON analysis_jobs(status);

CREATE TABLE analysis_results (
  id             INTEGER PRIMARY KEY,
  job_id         INTEGER NOT NULL UNIQUE REFERENCES analysis_jobs(id),
  case_id        INTEGER NOT NULL REFERENCES cases(id),
  evidence_id    INTEGER NOT NULL REFERENCES evidence(id),
  module_name    TEXT    NOT NULL,
  prediction_label TEXT,
  confidence     REAL,
  metrics_json   TEXT    NOT NULL,
  artifact_path  TEXT,
  review_status  TEXT    NOT NULL DEFAULT 'PENDING_REVIEW'
                         CHECK (review_status IN ('PENDING_REVIEW','VERIFIED_LEAD','DISMISSED')),
  reviewed_by    INTEGER REFERENCES users(id),
  reviewed_at    TEXT,
  created_at     TEXT    NOT NULL
);
CREATE INDEX idx_results_case ON analysis_results(case_id);

CREATE TABLE audit_logs (
  id          INTEGER PRIMARY KEY,
  user_id     INTEGER REFERENCES users(id),
  case_id     INTEGER REFERENCES cases(id),
  action      TEXT    NOT NULL,
  entity_type TEXT,
  entity_id   INTEGER,
  details_json TEXT,
  timestamp   TEXT    NOT NULL
);
CREATE INDEX idx_audit_case ON audit_logs(case_id);

-- Append-only enforcement at the storage layer, not just the API layer.
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;

CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END;
```

**Deferred deliberately:** `persons`, `face_embeddings`, `faiss.index`. 1:1 verification needs none of them. Document this as roadmap, not as a gap.

---

## 6. Result contract

Every module returns the same envelope. This is what makes five heterogeneous models look like one platform.

```json
{
  "model": {
    "name": "resnet50-ganface",
    "provenance": "pretrained:repo@revision",
    "version": "1.0"
  },
  "runtime": { "device": "cpu", "latency_ms": 412 },
  "inputs": { "filename": "cctv_04.jpg", "width": 1920, "height": 1080 },
  "outputs": { "label": "SYNTHETIC_SUSPECTED", "confidence": 0.87, "scores": { "real": 0.13, "fake": 0.87 } },
  "limitations": ["Classifier trained on GAN-generated faces; not a general manipulation detector."],
  "warnings": ["Face crop is 96x96; confidence reduced."]
}
```

`provenance` must be one of:

- `pretrained:<repo>@<rev>` — a published checkpoint, unmodified
- `published-coefficients:<citation>` — a reimplemented published statistical model
- `synthetic-demo` — trained or fitted on generated data for demonstration only
- `heuristic:<name>` — deterministic signal processing, no learned model

This field is surfaced verbatim in the UI and the PDF. It is the single cheapest credibility feature in the project.

---

## 7. API contract

All routes are prefixed `/api`. All except `/auth/login` and `/health` require `Authorization: Bearer <jwt>`.

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/login` | — | Email + password → JWT (8 h) |
| GET | `/auth/me` | any | Current user |
| GET | `/cases` | any | List cases |
| POST | `/cases` | EXAMINER | Create case |
| GET | `/cases/{id}` | any | Case + evidence + result summary |
| PATCH | `/cases/{id}` | EXAMINER | Update status/summary |
| POST | `/cases/{id}/evidence` | EXAMINER | Multipart upload; hashes immediately |
| GET | `/evidence/{id}` | any | Metadata incl. SHA-256 |
| GET | `/evidence/{id}/file` | any | Authenticated stream of the original |
| GET | `/evidence/{id}/verify` | any | Re-hash from disk → `MATCH` / `MISMATCH` |
| GET | `/evidence/{id}/artifacts/{artifact_id}` | any | Stream a derived artifact |
| POST | `/analyze` | EXAMINER | `{evidence_id, modules[]}` → `202 {job_ids}` |
| POST | `/analyze/live` | EXAMINER | Bypasses replay mode; used for the live demo path |
| GET | `/jobs/{id}` | any | Job status + error |
| GET | `/cases/{id}/results` | any | All results, grouped by evidence |
| PATCH | `/results/{id}/review` | EXAMINER | `VERIFIED_LEAD` / `DISMISSED` |
| GET | `/cases/{id}/audit` | any | Audit trail |
| POST | `/cases/{id}/report` | EXAMINER | Build PDF → artifact id |
| GET | `/system/models` | any | Model inventory + measured latency |
| GET | `/health` | — | Liveness + DB + vault writability |

### 7.1 Security rules for file handling

1. Never accept a client-supplied path. Store as `originals/<sha[:2]>/<sha256>.<ext>`.
2. Derive `ext` from a MIME allowlist, not from the filename.
3. Reject uploads > 25 MB with `413`.
4. Serve files only through DB lookups, never a static mount of `evidence_vault/`.
5. Send `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
6. Set the original read-only on disk after hashing (defence in depth; the API is the real control).
7. `evidence_vault/` and `weights/` are gitignored.

---

## 8. Module specifications

Shared helper — **one detector for the whole system**:

```
pipelines/face_detect.py
  detect_faces(image_bgr) -> [ {bbox, kps, det_score, crop_112, crop_224} ]
  Uses SCRFD from buffalo_l. Largest-and-most-central first.
```

This removes MTCNN, removes a second model download, and guarantees that `image_verify` and `face_match` see identical crops.

### 8.1 `image_verify` — synthetic-face and manipulation screening

**Input:** IMAGE.

**Steps:**
1. Decode; record dimensions.
2. Detect faces (max 3, largest first).
3. For each face: resize to model input, normalize, classify → `P(fake)`.
4. Compute ELA: resave JPEG at quality 90, absolute difference, amplify ×15, colormap.
5. Parse EXIF: camera make/model, software, `DateTimeOriginal`, GPS. Flag `software != camera make` as a soft signal.
6. Persist artifacts: `ela_<n>.png`, `crop_<n>.jpg`.

**Output:**
```json
{"label":"SYNTHETIC_SUSPECTED","confidence":0.87,
 "outputs":{"faces":3,"max_fake_score":0.87,"ela_mean":4.12,"ela_p95":31.0,
            "exif":{"make":"Canon","software":"Adobe Photoshop 25.0"}},
 "warnings":["EXIF software differs from camera make."]}
```

**Decision rule:** `>= 0.80 SYNTHETIC_SUSPECTED` · `0.60–0.80 INCONCLUSIVE` · `< 0.60 NO_SYNTHETIC_INDICATOR`. No face → skip classifier, run ELA/EXIF only, set `label: "NO_FACE_DETECTED"` and `confidence: null`.

**Limitations (verbatim in UI):** "Trained on GAN-generated faces. Does not detect splicing, cloning, or face-swap manipulation. ELA is indicative only and is defeated by recompression."

**Day 0 gate:** the checkpoint's label polarity must be confirmed on one known-real and one known-fake image. Inverted labels are the single most common failure here.

### 8.2 `face_match` — 1:1 verification

**Input:** two IMAGE evidence items (or one image containing two faces).

**Steps:** detect → align (112×112 ArcFace template) → L2-normalize → cosine similarity.

**Output:**
```json
{"label":"MATCH","confidence":0.71,
 "outputs":{"cosine":0.71,"thresholds":{"match":0.50,"inconclusive":0.35}},
 "warnings":[]}
```

**Thresholds:** defaults `>= 0.50 MATCH` · `0.35–0.50 INCONCLUSIVE` · `< 0.35 NO_MATCH`, **calibrated on Day 0** with 5 same-person and 5 different-person pairs and recorded in `config.py` with a calibration date.

> v1 specified 0.65/0.45. Those are strict same-domain thresholds; on compressed CCTV crops they will return `INCONCLUSIVE` for genuine matches. Calibrate, do not copy.

**Limitations:** "Similarity is not identity. Thresholds are calibrated on a small local set, not a forensic population study."

### 8.3 `video_scan` — sampled-frame object detection

**Input:** VIDEO. Hard caps: first **60 seconds**, **12 frames** (uniform sampling, with scene-change preference if cheap).

**Steps:** decode → sample → two detectors on every frame → per-frame detections
with a `source` tag → aggregate. Detector 1 is the unchanged COCO YOLOv8n
(`scissors`, `baseball bat`). Detector 2 is a research-only 9-class weapon YOLOv8n
trained on CPU for this project; it is loaded **only** if its held-out gate record
says `passed: true`. ReportLab provenance leads with the cautionary
`trained:weapons_v1-research-only-unverified` string whenever both run.

**Output:**
```json
{"label":"OBJECTS_DETECTED","confidence":0.64,
 "outputs":{"frames_sampled":12,"duration_s":47.2,
   "classes":{"person":31,"car":6,"scissors":1},
   "timeline":[{"t":3.0,"objects":[{"cls":"person","conf":0.91,"bbox":[..]}]}],
   "flagged_frames":[{"t":22.4,"cls":"scissors","conf":0.58}]}}
```

**Label rule:** a COCO `scissors` / `baseball bat` above 0.45, or any research-only
weapon detection above 0.50, → `OBJECT_OF_INTEREST`. Otherwise `OBJECTS_DETECTED`
or `NO_DETECTIONS`.

**Measured gate (held-out 64 images, 108 instances):** mAP50 **0.6583**,
mAP50-95 0.502, gate minimum 0.40 — **PASS**. Per-class mAP50: Handgun 0.981,
Shotgun 0.859, SMG 0.765, Knife 0.711, Sniper 0.705, Bazooka 0.563,
Automatic Rifle 0.511, Grenade Launcher 0.470, Sword 0.361. Dataset: 621 unique
images (train 486 / val 71 / test 64), 1,275 original boxes plus 120 converted
knife VLM boxes. Source licence and consent are **unverified**; the images are
research-only and are never demo fixtures.

**Deployment setting (measured 2026-11-30):** inference runs at 512 px with
test-time augmentation, not the 416 px training baseline. On the same held-out
split this measured mAP50 **0.7097** and mAP50-95 0.5302 at ~132 ms/frame on
CPU. The gate remains the 416 baseline result recorded in `metrics.json`; the
`deployment` block records the higher-accuracy setting `video_scan` actually
uses. The improvement is a single 64-image split, so it is not a claim of
generalisation.

**Limitations:** "Sampled frames only; no tracking, no continuity. The weapon
detector is a research-only prototype trained on web images with unverified
licence and consent. It is not a validated forensic classifier, detects no
intent, and must not be treated as evidence of possession or use."

Artifacts: 3 annotated keyframe JPEGs for the UI.

### 8.4 `audio_scan` — transcription and signal screening

**Input:** AUDIO. Hard cap **120 seconds**.

**Steps:**
1. Decode to 16 kHz mono.
2. faster-whisper `base` int8 → segments with timestamps.
3. Render waveform + mel spectrogram PNG.
4. Spectral screen: energy above 16 kHz relative to total, spectral flatness, and a band-energy discontinuity score.

**Output:**
```json
{"label":"TRANSCRIBED","confidence":null,
 "outputs":{"language":"en","duration_s":38.4,
   "segments":[{"start":0.0,"end":4.2,"text":"..."}],
   "synthetic_suspicion":0.31,
   "spectral":{"hf_energy_ratio":0.02,"flatness":0.11}},
 "limitations":["Synthetic-speech score is a heuristic, not a trained detector."]}
```

**Label rule:** `synthetic_suspicion >= 0.65` → `SPECTRAL_ANOMALY`, else `TRANSCRIBED`. Confidence is `null` on the transcription path — do not fabricate a number.

### 8.5 `genetic_screen` — HIrisPlex-S pigmentation

**Input:** CSV of 41 allele counts (0 / 1 / 2 / NA) keyed by rsID. This is the published webtool format; **no VCF, no FASTA, no Biopython, no strand alignment** in the MVP.

**Steps:**
1. Validate all 41 rsIDs present; coerce `NA`.
2. Enforce dependencies: missing `rs12913832` → no eye prediction. Missing all 11 `MC1R` → no hair prediction.
3. Score three independent models:
   - eye: 6 SNPs → `blue | intermediate | brown`
   - hair: 22 SNPs → `blond | brown | red | black` (+ light/dark shade)
   - skin: 36 SNPs → `very_pale | pale | intermediate | dark | dark_to_black`
4. Normalize probabilities to sum to 1; return top class + full distribution.

**Output:**
```json
{"label":"BROWN_EYES / DARK_HAIR / INTERMEDIATE_SKIN","confidence":0.74,
 "outputs":{"eye":{"brown":0.74,"intermediate":0.15,"blue":0.11},
            "hair":{"black":0.61,"brown":0.30,"blond":0.07,"red":0.02},
            "skin":{"intermediate":0.58,"pale":0.22,"dark":0.12,
                    "very_pale":0.05,"dark_to_black":0.03},
            "missing_loci":["rs1805006"]},
 "limitations":["Probabilistic pigmentation estimate from 41 loci. Not an identification, not an ancestry estimate, and not valid for real forensic casework."]}
```

**Day 0 decision gate — pick one and record it:**

- **Path A (preferred):** transcribe published HIrisPlex-S logistic-regression coefficients from the 2017/2018 supplements. `provenance = "published-coefficients:Walsh2017"`. Validate against the published example profiles. ~2 h.
- **Path B (fallback):** fit a small multinomial model on a **synthetic** genotype set generated from published allele frequencies and effect directions. `provenance = "synthetic-demo"`. ~2 h.

Either way the disclaimer is mandatory and the provenance is machine-readable. **Do not claim a trained GradientBoosting model** — there is no public genotype→phenotype dataset for these 41 loci, and the claim is trivially falsifiable by anyone who knows the literature.

**Input policy:** synthetic or published example genotypes only. The upload screen for this modality must state that real genetic data must not be submitted. FDP is legally restricted in multiple jurisdictions.

### 8.6 `identity_match` — opt-in 1:1 demo enrollment (post-MVP)

**Input:** IMAGE / VIDEO / AUDIO. Available only when a consenting participant
has enrolled reference media under `backend/identity/incoming/`.

**Enrollment:** `backend/scripts/enroll_identity.py` requires `CONSENT.json`,
`profile.json`, at least three face references (images or sampled video frames,
each containing exactly one face) and at least two voice references (audio or
video with speech). It writes averaged 512-D ArcFace and 192-D ECAPA-TDNN
embeddings plus hashed provenance into `backend/identity/enrolled/`. Enrollment
is refused when references look like more than one person.

**Steps:** face → SCRFD + ArcFace cosine; voice → official SpeechBrain
ECAPA-TDNN (PyTorch, CPU) cosine. Channels are independent and reported
separately. The profile is released only when every applicable channel reaches
its match threshold; any `INCONCLUSIVE` or `NO_MATCH` withholds it.

**Output:**
```json
{"label":"IDENTITY_VERIFIED","confidence":0.92,
 "outputs":{"profile_released":true,
   "profile":{"display_name":"...","details":{},
              "disclaimer":"DEMO PROFILE — NOT an official criminal record"},
   "analyses":{"face":{"status":"MATCH","score":0.94},
               "voice":{"status":"NOT_APPLICABLE","score":null}}}}
```

**Thresholds:** face 0.50 / 0.35, voice 0.50 / 0.35. Demonstration settings,
not calibrated forensic thresholds. Leave-one-out on the enrolled subject's own
references measured face 0.754–0.809 and voice 0.622–0.739; unrelated synthetic
faces scored −0.025–0.002 and unrelated speech 0.026–0.146. An earlier ONNX
ECAPA conversion was rejected after it produced false accepts (unrelated
speakers up to 0.87). See `backend/identity/CALIBRATION.md`.

**Limitations:** one-to-one against a single enrollment only; no gallery, no
watchlist, no 1:N search; profile is self-declared demo data, not an official
record; similarity is not proof of identity. Revocation is deletion of the
`enrolled/` directory and reference media.

---

## 9. Inference worker

```python
# app/worker.py (shape, not final code)
_jobs: queue.Queue[int] = queue.Queue(maxsize=8)

def enqueue(job_id: int) -> None:      # raises QueueFull -> HTTP 429
def start() -> None:                   # one daemon thread, started in lifespan
def _loop() -> None:
    while True:
        job_id = _jobs.get()
        with SessionLocal() as db:
            mark_running(db, job_id)
            try:
                with timeout(MODULE_TIMEOUTS[module]):
                    result = PIPELINES[module](ctx)
                persist(db, job_id, result)
            except Exception as exc:
                mark_failed(db, job_id, repr(exc))
            finally:
                _jobs.task_done()
```

Rules:

- Exactly one thread, forever. Do not add a second.
- The worker owns its DB session; never share a session across threads.
- `timeout` runs the pipeline in a child thread and abandons it on expiry. Accept the leaked thread; log it. Do not attempt to kill threads.
- Startup sweep: `RUNNING` and `started_at` older than `2 × timeout` → `FAILED("interrupted")`.

---

## 10. Frontend specification

### 10.1 Pages

| Page | Contents |
|---|---|
| `/login` | Email/password, error state, seeded credentials hint in demo mode |
| `/cases` | Table: case number, title, status, evidence count, last activity. "New case" modal |
| `/cases/:id` | The workspace — see below |
| `/reports/:caseId` | Rendered report summary + download button |

### 10.2 Case Workspace layout

```
+-------------------------------------------------------------+
| Case CR-2026-0142  [UNDER_REVIEW]            Export dossier |
| Disclaimer banner (persistent)                              |
+------------------+------------------------------------------+
| EVIDENCE         |  RESULT INSPECTOR                        |
|  img_0412.jpg    |  [Image] [Face] [Video] [Audio] [DNA]    |
|  cctv_lobby.mp4  |                                          |
|  interview.wav   |  +------------------------------------+  |
|  profile.csv     |  | Image verification                 |  |
|                  |  | SYNTHETIC_SUSPECTED  87%           |  |
| [+ Upload]       |  | Provenance: pretrained:...         |  |
|                  |  | [ Original | ELA overlay ] slider   |  |
| Run analysis ->  |  | Limitations: ...                   |  |
| job progress     |  | ( ) Verified lead  ( ) Dismissed   |  |
|                  |  +------------------------------------+  |
+------------------+------------------------------------------+
| Tabs: Results | Audit trail | Evidence details              |
+-------------------------------------------------------------+
```

### 10.3 Components

| Component | Responsibility |
|---|---|
| `DisclaimerBanner` | Persistent, non-dismissible decision-support notice |
| `ResultCard` | Label, confidence bar, provenance chip, limitations, artifact preview |
| `ConfidenceBar` | Renders `null` as "n/a" — never as 0% |
| `OverlaySlider` | Before/after slider; used for original vs ELA |
| `JobProgress` | Per-module status pills, driven by `usePolling` |
| `ReviewControls` | VERIFIED_LEAD / DISMISSED, disabled for non-EXAMINER |
| `AuditTable` | Read-only, newest first |
| `ModalityBadge` | Colour-coded modality chip |
| `ProvenanceChip` | Colour by provenance class; `synthetic-demo` renders amber |

### 10.4 Data fetching

`api/client.ts` — fetch wrapper, injects JWT, throws typed `ApiError`, 401 → logout.
`hooks/usePolling.ts` — polls a URL at 1 s until a terminal status, cancels on unmount.
No React Query, no Redux. The app has four pages; a state library is overhead.

---

## 11. Demo strategy

### 11.1 Seed data

`backend/scripts/seed.py` builds three cases and writes **real pipeline outputs** into the DB:

| Case | Evidence | Exercises |
|---|---|---|
| `CR-2026-0141` — "ATM vestibule incident" | 2 images, 1 video | image_verify, face_match, video_scan |
| `CR-2026-0142` — "Intercepted call" | 1 audio, 1 image | audio_scan, image_verify |
| `CR-2026-0143` — "Trace sample" | 1 DNA CSV | genetic_screen |

Fixtures live in `backend/fixtures/<case>/results.json` and are loaded by `seed.py`. The DB is disposable; the fixtures are versioned.

### 11.2 Replay mode

`DEMO_MODE=replay` (default for the demo build):

- `POST /analyze` returns job ids immediately.
- The worker sleeps a realistic 400–1200 ms per module, then loads the fixture instead of running inference.
- The UI behaves identically, including progress pills.
- One endpoint — `POST /analyze/live` — bypasses replay for the hero path.

This is disclosed in the README and on the About screen: *"Heavy modules are precomputed for demo pacing; the live path is face verification."*

### 11.3 Demo script (5 minutes)

| Time | Beat |
|---|---|
| 0:00 | Problem: five tools, no chain of custody. One line, no slides. |
| 0:30 | Login. Case list. Open `CR-2026-0141`. |
| 1:00 | Evidence tab. Point at the SHA-256. Click **Verify integrity** → MATCH. |
| 1:30 | Tamper a copy on disk in a terminal. Click verify again → **MISMATCH**, audit entry appears. |
| 2:15 | Run analysis. Job pills progress. Five result cards populate. |
| 3:00 | Image card: synthetic face, 87%. Drag the ELA slider. Read the limitation aloud. |
| 3:30 | **Live hero:** upload two images → face verification → 0.71 MATCH, 0.9 s. |
| 4:00 | Review controls → VERIFIED_LEAD → audit entry shows reviewer and timestamp. |
| 4:20 | Video card: timeline, flagged frame. Audio card: transcript segments. DNA card: probabilities + amber `synthetic-demo` provenance chip. |
| 5:00 | Export dossier. Open the PDF. Close on the disclaimer page. |

### 11.4 Failure drills (do these on Day 3)

1. Kill the backend mid-analysis → restart → job shows `FAILED("interrupted")`, UI recovers.
2. Upload a 40 MB file → `413` with a human-readable message.
3. Upload a `.txt` renamed to `.jpg` → rejected by MIME sniff.
4. Run with the network adapter disabled → everything still works.
5. Delete a model weight → module fails gracefully with a clear error, other modules unaffected.

---

## 12. Day 0 checklist (gate — do this before anything else)

**3 hours. Nothing on Day 1 starts until every box is ticked.**

### Environment
- [ ] Python 3.11 installed and `py -3.11 -V` works (the machine has 3.15 — do not use it)
- [ ] `backend/.venv` created and activated
- [ ] `pip install` completes for: fastapi, uvicorn, python-multipart, sqlalchemy, pydantic, pyjwt, bcrypt, numpy>=2.0,<2.8, opencv-python, pillow, onnxruntime, faster-whisper, reportlab, matplotlib, pytest, httpx
- [ ] `torch` + `torchvision` CPU wheels installed; `torch.cuda.is_available()` may be `False`
- [ ] `insightface` installed from the **prebuilt cp311 wheel** (or DeepFace fallback chosen and recorded)
- [ ] `pip freeze > requirements.lock.txt`
- [ ] `node -v` ≥ 20; `npm create vite@latest` succeeds

### Weights (all downloaded, all checksummed)
- [ ] `buffalo_l` present at `~/.insightface/models/buffalo_l/` (manual zip if the auto-download is blocked)
- [x] Synthetic-image checkpoint chosen by measurement: 4/4 correct on two StyleGAN portraits and two real photographs (`backend/weights/deepfake_selection.json`)
- [x] `yolov8n.pt` loads under ultralytics on CPU (the earlier "ONNX only, no ultralytics" plan was dropped)
- [ ] `faster-whisper base` downloaded and transcribes a 10 s clip
- [ ] HIrisPlex-S path A or B chosen; coefficient table or synthetic generator committed

### Validation
- [ ] `scripts/smoke_test.py` runs all five modules on sample files and exits 0
- [x] Latency table in §3.3 filled with measured values
- [ ] Face thresholds calibrated on 5 same + 5 different pairs; values recorded in `config.py` (only 1 same + 1 different measured so far)
- [x] `backend/scripts/seed.py` generates three cases from sample media (6 real pipeline runs, all successful)
- [x] Sample media sourced: **no real people's faces**; two visually verified StyleGAN portraits from Wikimedia Commons plus faceless photographs, synthetic SAPI speech and fabricated DNA counts

### Decisions recorded in `DECISIONS.md`
- [ ] insightface wheel vs DeepFace
- [ ] deepfake checkpoint + label polarity evidence
- [ ] HIrisPlex path A vs B
- [ ] Face match thresholds + calibration pairs

---

## 13. Three-day schedule

### Day 1 — Backbone (10 h)

| Block | Work | Verification |
|---|---|---|
| 1.0 h | `config.py`, `db.py`, `models.py`, `create_all`, WAL, triggers | 6 tables exist; audit UPDATE raises |
| 1.0 h | `security.py`: bcrypt, JWT, `get_current_user`, `require_role`, `audit()` | login returns a usable token |
| 2.0 h | `auth.py`, `cases.py` routers + schemas | create/list/get case via `/docs` |
| 2.0 h | `evidence.py`: upload, hash, store, `verify`, authenticated file serving | hash matches `certutil -hashfile` |
| 4.0 h | React shell: Vite + Tailwind + router, login, case list, case create, upload | upload from browser lands in the vault |

### Day 2 — Modules (10 h)

| Block | Work | Verification |
|---|---|---|
| 0.75 h | `worker.py`, `analysis_jobs`, `POST /analyze`, `GET /jobs/{id}`, dummy module | dummy job QUEUED→DONE via polling |
| 1.5 h | `face_detect` + `image_verify` + ELA artifact | real image → label + ELA png |
| 2.0 h | `face_match` + calibration | 10 pairs separated by ≥ 0.05 margin; sample size documented as a limitation |
| 1.5 h | `video_scan` | 12 frames, timeline JSON, 3 annotated frames |
| 1.75 h | `audio_scan` | transcript segments + spectrogram png |
| 1.5 h | `genetic_screen` + CSV validation | example profile → 3 distributions |
| 1.0 h | Wire all five into `PIPELINES`, module timeouts, error paths | all five run on one evidence set |

### Day 3 — Experience and proof (8 h)

| Block | Work | Verification |
|---|---|---|
| 2.0 h | Result inspector: 5 cards, ELA slider, provenance chips, review controls | all results render, review persists |
| 1.0 h | Audit tab + PDF dossier (ReportLab) | PDF contains hashes + disclaimers |
| 1.0 h | `seed.py` + replay mode + fixtures | three cases load offline |
| 1.0 h | E2E pass + 5 failure drills + fixes | all drills behave |
| 1.0 h | README (latency table, limitations, claims audit), `.gitignore`, final `pip freeze` | README is submission-ready |
| 2.0 h | Rehearse twice, fix friction, record backup video | demo runs in under 5 minutes |

### If you only have 24 hours

The full plan is 31 hours. Items 1–10 below total **6.5 hours**, landing you at ~24.5. Item 11 is a final resort if you are still over. Expect 5/5 modality coverage but a plainer interface.

| # | Cut | Saves | Cost |
|---|---|---|---|
| 1 | PDF dossier → print-friendly HTML view | 1.0 h | Weaker export story; still hash-stamped |
| 2 | Five bespoke result cards → one generic result table | 1.0 h | Less visual polish, same information |
| 3 | Rehearsal 2.0 h → 1.0 h | 1.0 h | Higher demo risk; record the backup video first |
| 4 | Video keyframes 12 → 4 | 0.5 h | Coarser timeline |
| 5 | Audio spectral screen removed | 0.5 h | Transcription only; drop the anomaly claim |
| 6 | Audit tab UI → raw JSON in a modal | 0.5 h | Still auditable, less presentable |
| 7 | Seed cases 3 → 2 | 0.5 h | One fewer narrative |
| 8 | ELA overlay slider → static side-by-side | 0.5 h | Loses the best interaction moment |
| 9 | `face_match` limited to one image with two faces | 0.5 h | No cross-evidence comparison |
| 10 | Case CRUD → create + list only | 0.5 h | No editing after creation |
| 11 | Deepfake classifier removed, ELA + EXIF only | 1.5 h | **Only if still over budget** — gutting a modality |

**Do not cut:** integrity verification, the examiner review workflow, provenance fields, the disclaimers, or replay mode. Those are the differentiators, and they are cheap.

---

## 14. Repository blueprint

```
crime-vision-ai/
├── BLUEPRINT.md                  # this document
├── DECISIONS.md                  # Day 0 gate results
├── README.md                     # setup, latency table, limitations, claims audit
├── .gitignore                    # weights/, evidence_vault/, *.db, .venv, node_modules, .env
├── .env.example
├── run.ps1                       # one-command local start (backend + frontend)
├── backend/
│   ├── requirements.txt
│   ├── requirements.lock.txt
│   ├── app/
│   │   ├── main.py               # app factory, lifespan: worker start + startup sweep
│   │   ├── config.py             # settings, thresholds, MODULE_TIMEOUTS, DEMO_MODE
│   │   ├── db.py                 # engine, SessionLocal, WAL pragma, Base
│   │   ├── models.py             # 6 ORM models + triggers
│   │   ├── schemas.py            # Pydantic request/response
│   │   ├── security.py           # bcrypt, JWT, RBAC deps, sha256_file
│   │   ├── audit.py              # audit(db, user, case, action, ...)
│   │   ├── storage.py            # vault paths, safe writes, read-only, ext allowlist
│   │   ├── worker.py             # single-thread queue, timeouts, status transitions
│   │   ├── deps.py               # get_db, get_current_user, require_examiner
│   │   ├── routers/
│   │   │   ├── auth.py           # login, me
│   │   │   ├── cases.py          # CRUD + audit list
│   │   │   ├── evidence.py       # upload, verify, file, artifacts
│   │   │   ├── analyze.py        # analyze, jobs, results, review
│   │   │   ├── reports.py        # dossier build
│   │   │   └── system.py         # health, models, latency
│   │   └── pipelines/
│   │       ├── base.py           # ModuleResult, envelope builders, limits
│   │       ├── face_detect.py    # SCRFD wrapper, shared by two modules
│   │       ├── image_verify.py   # classifier + ELA + EXIF
│   │       ├── face_match.py     # 1:1 cosine
│   │       ├── video_scan.py     # keyframes + YOLOv8 ONNX
│   │       ├── audio_scan.py     # faster-whisper + spectrogram + heuristic
│   │       ├── genetic_screen.py # 41-locus scoring + validation
│   │       └── report_pdf.py     # ReportLab dossier
│   ├── scripts/
│   │   ├── smoke_test.py         # Day 0 gate: all five models, latency printout
│   │   ├── seed.py               # three demo cases from fixtures
│   │   ├── calibrate_face.py     # threshold calibration, writes config
│   │   └── export_yolo.py        # one-time ultralytics -> ONNX
│   ├── fixtures/                 # per-case results.json + sample media
│   ├── tests/
│   │   ├── test_api.py           # auth, cases, upload, analyze happy path
│   │   ├── test_integrity.py     # MATCH / MISMATCH / 413 / MIME rejection
│   │   └── test_pipelines.py     # each pipeline returns a valid envelope
│   ├── weights/                  # gitignored
│   └── evidence_vault/           # gitignored
└── frontend/
    ├── package.json
    ├── vite.config.ts            # proxy /api -> :8000
    ├── tailwind.config.js
    ├── index.html
    └── src/
        ├── main.tsx
        ├── App.tsx               # router + auth guard
        ├── api/client.ts
        ├── api/types.ts          # mirrors schemas.py
        ├── hooks/usePolling.ts
        ├── components/
        │   ├── DisclaimerBanner.tsx
        │   ├── ResultCard.tsx
        │   ├── ConfidenceBar.tsx
        │   ├── OverlaySlider.tsx
        │   ├── JobProgress.tsx
        │   ├── ReviewControls.tsx
        │   ├── AuditTable.tsx
        │   ├── ModalityBadge.tsx
        │   └── ProvenanceChip.tsx
        └── pages/
            ├── Login.tsx
            ├── CaseDashboard.tsx
            ├── CaseWorkspace.tsx
            └── ReportView.tsx
```

---

## 15. Test plan

### 15.1 Automated (pytest, ~12 tests)

| Test | Assertion |
|---|---|
| `test_login_success` | 200 + token decodes |
| `test_login_bad_password` | 401 |
| `test_requires_auth` | 401 on `/cases` |
| `test_create_case` | 201 + audit row `CASE_CREATED` |
| `test_upload_hashes` | stored SHA-256 equals locally computed |
| `test_verify_match` | `MATCH` |
| `test_verify_mismatch` | flip one byte → `MISMATCH` + audit row |
| `test_upload_too_large` | 413 |
| `test_upload_wrong_mime` | 415 |
| `test_analyze_creates_jobs` | one job per requested module |
| `test_review_records_reviewer` | `reviewed_by` and `reviewed_at` set |
| `test_audit_append_only` | direct UPDATE raises `IntegrityError` |

### 15.2 Manual (Day 3, 45 minutes)

1. Fresh clone → `run.ps1` → seeded login → all three cases open.
2. Every one of the 5 cards shows label, confidence, provenance, limitations.
3. Overlay slider moves and is keyboard-accessible.
4. Review as EXAMINER works; as a logged-out user it does not.
5. Dossier PDF opens, contains every hash, ends with the disclaimer page.
6. Network disabled → full demo still works.
7. The five failure drills in §11.4.

---

## 16. Risk register

| Risk | Likelihood | Impact | Mitigation | Trigger for fallback |
|---|---|---|---|---|
| `insightface` wheel fails | Medium | High | Prebuilt cp311 wheel; DeepFace `Facenet512` fallback | 30 min on Day 0 |
| Deepfake checkpoint wrong polarity or poor quality | High | High | Test on 1 real + 1 fake before Day 1; keep ELA as independent signal | 45 min |
| CPU too slow for the demo | High | High | Replay mode + one live path | Day 2, if any module > 3x budget |
| HIrisPlex coefficients unavailable | Medium | Medium | Path B synthetic-demo model, amber provenance chip | Day 0 |
| Time overrun | High | High | §13 cut list, applied in order | Day 3 12:00 |
| Model download blocked at demo time | Low | Fatal | All weights committed locally and checksummed on Day 0 | — |
| Judge asks "is this real?" | Medium | Medium | `provenance` field on every result + README limitations | — |
| Reference in v1 does not exist | Medium | High | Verify every citation before submission | Day 3 |

---

## 17. Governance and ethics (non-negotiable)

1. **Every result is a lead.** The phrase "decision support, not identification" appears in the UI, the PDF, and the README.
2. **Originals are immutable.** Derived artifacts never overwrite sources, and the verify endpoint proves it.
3. **Provenance is explicit.** No result is shown without a machine-readable model source.
4. **No real biometric or genetic data in case evidence.** Demo media uses synthetic or licensed faces; the DNA module accepts synthetic genotypes only and says so on the upload screen. The one exception is an explicitly consented, revocable self-enrollment for the separate `identity_match` demo — stored outside the evidence vault, never used as case evidence, never searchable as a gallery.
5. **Genetic phenotyping is legally restricted** in multiple jurisdictions. The module is labelled illustrative and is not presented as forensic capability.
6. **No cloud calls at runtime.** The offline claim is literally true in v2 — this is an improvement over v1, which recommended Groq and Cloudflare Tunnel.
7. **Thresholds are disclosed.** Face-match cutoffs ship with their calibration date and sample size.

---

## 18. Post-MVP roadmap

| Phase | Work | Prerequisite |
|---|---|---|
| 2 (Days 4–7) | 1:N gallery: `persons`, `face_embeddings`, NumPy brute-force cosine (FAISS only above ~50k). Not built: the enrolled-identity demo is deliberately 1:1 only. | Stable 1:1 |
| 2 | Audio deepfake classifier (CNN-BiLSTM on mel-spectrograms) | Labelled dataset + GPU |
| 2 | Video tracking (ByteTrack) + longer clips | GPU or ONNX optimization |
| 3 (Days 8–14) | ~~BLIP scene captioning, cross-modal timeline~~ — delivered offline on CPU; see Appendix C | Small local checkpoints |
| 3 | ~~Local LLM case assistant via Ollama, strictly offline~~ — delivered with local Qwen 0.5B, no Ollama service | Small local checkpoint |
| 3 | Leaflet geo-triage map (cached tiles for offline) | — |
| 3 | ~~Three.js scene reconstruction~~ — replaced by a coarse monocular ground-plane sketch; true reconstruction remains out of scope | — |
| 4 | Docker Compose, ONNX quantization, optional GPU profile | — |

---

## 19. Submission checklist

### Claims audit
- [ ] "GPU" removed from title, abstract, slides, README
- [ ] No mention of Groq, Cloudflare Tunnel, or Vercel in the offline claim
- [ ] "Weapon detection" replaced with "bladed/blunt object detection"
- [ ] "Deepfake detection" scoped to "GAN-face screening" + ELA
- [ ] "Signed PDF" replaced with "hash-stamped dossier"
- [ ] "Trained GradientBoosting SNP model" removed

### Evidence of engineering
- [ ] Latency table with measured values in README
- [ ] `DECISIONS.md` with Day 0 gate results
- [ ] Audit log screenshot showing a `MISMATCH` verification
- [ ] Provenance chips visible in at least one screenshot

### Academic integrity
- [ ] Every reference in §20 independently verified to exist
- [ ] v1's uncited reference 3 removed or replaced with a real source
- [ ] Any AI-assisted text disclosed per institution policy

### Demo resilience
- [ ] Backup screen recording (≤ 5 min) on the presentation machine
- [ ] Seeded DB committed as `fixtures/`, rebuildable in one command
- [ ] Weights present offline
- [ ] `run.ps1` tested from a clean shell

---

## 20. References

### Verified technical foundations

1. Walsh, S., et al. (2017). Global skin colour prediction from DNA. *Human Genetics*, 136, 847–863. — HIrisPlex-S skin model (36 SNPs).
2. Walsh, S., et al. (2014). Developmental validation of the HIrisPlex system. *Forensic Science International: Genetics*, 13, 42–53. — hair/eye model (22/6 SNPs).
3. Chaitanya, L., et al. (2018). The HIrisPlex-S system for eye, hair and skin colour prediction from DNA. *Forensic Science International: Genetics*, 35, 123–135. — the 41-plex system.
4. Deng, J., et al. (2019). ArcFace: Additive Angular Margin Loss for Deep Face Recognition. *CVPR*. — 512-D embeddings.
5. Guo, J., Deng, J., Lattas, A., & Zafeiriou, S. (2021). Sample and Computation Redistribution for Efficient Face Detection. *arXiv:2105.04714*. — SCRFD, the detector shipped in `buffalo_l` (not RetinaFace).
6. Korshunov, P., & Marcel, S. (2018). DeepFakes: a New Threat to Face Recognition? *arXiv:1812.08685*. — synthetic-face detection context.
7. Farid, H. (2009). Image Forgery Detection. *IEEE Signal Processing Magazine*, 26(2), 16–25. — ELA and compression forensics.
8. Jocher, G., et al. (2023). Ultralytics YOLOv8. — object detection.
9. Radford, A., et al. (2023). Robust Speech Recognition via Large-Scale Weak Supervision. *ICML*. — Whisper.
10. Erasmus MC. *HIrisPlex-S Eye, Hair and Skin Colour DNA Phenotyping Webtool* — https://hirisplex.erasmusmc.nl/

### Inherited from v1 — resolution (checked 2026-11-29)

| v1 ref | Resolution |
|---|---|
| Tamer et al. (2026), *SciNexuses* 3:138–151 | **Verified.** Anas Tamer, Abdelrahman Sherif, Nada Wafaei, Tasneem Sakr, Taghreed Mohamed, Ahmed AbdelQuder, Ahmed Hossam, "An Integrated AI-Based Forensic Analysis Platform for Multimodal Biometric, Genetic, and Digital Evidence", *SciNexuses* 3 (2026), 138–151. DOI: 10.61356/j.scin.2026.3679. |
| Rao et al. (2026), *AIJMR* | **Removed as unverifiable.** No matching AIJMR paper was found; do not cite it. A different, verified paper by P. A. Rao (2026), "Machines as Analysts: AI-Assisted Decision-Making and Evidence Interpretation in Forensic Science", DOI: 10.69968/agph.2026.1861.320-330, supports the human-review claim and is cited in the report instead. |
| "AI-Powered Multimodal Forensic Evidence System (2026)" | **Removed** — no authors and no venue. |
| Alnaqbi & Ikuesan (2026), ECCWS | **Removed as unverifiable** — no proceedings record found. |

A fabricated citation in a forensic submission is worse than a missing feature. Only the verified references above appear in submission material.

---

## Appendix A — `metrics_json` quick reference

| Module | Required keys in `outputs` |
|---|---|
| `image_verify` | `faces`, `max_fake_score`, `ela_mean`, `ela_p95`, `exif` |
| `face_match` | `cosine`, `thresholds`, `faces_a`, `faces_b` |
| `video_scan` | `frames_sampled`, `duration_s`, `classes`, `timeline`, `flagged_frames` |
| `audio_scan` | `language`, `duration_s`, `segments`, `synthetic_suspicion`, `spectral` |
| `genetic_screen` | `eye`, `hair`, `skin`, `missing_loci` |
| `identity_match` | `analyses`, `profile` (only on successful 1:1 verification) |
| `scene_describe` | `captions`, `summary`, `source` |
| `scene_3d` | `objects`, `object_count`, `assumptions`, `frames_sampled` |
| `text_scan` | `summary`, `keywords`, `time_references`, `language_hint` |
| `forensic_timeline` | `events`, `correlations`, `window_s` |
| `evidence_fusion` | `modality_matrix`, `links`, `brief`, `open_questions` |

## Appendix B — configuration defaults

```python
MAX_UPLOAD_BYTES       = 25 * 1024 * 1024
ALLOWED_MIME           = {"image/jpeg","image/png","image/webp",
                          "video/mp4","video/quicktime",
                          "audio/wav","audio/mpeg","audio/mp4","audio/ogg",
                          "text/csv","text/plain"}
VIDEO_MAX_SECONDS      = 60
VIDEO_MAX_FRAMES       = 12
AUDIO_MAX_SECONDS      = 120
TEXT_MAX_CHARS         = 20000
CHAT_MAX_TOKENS        = 256
CAPTION_MAX_TOKENS     = 40
WORKER_THREADS         = 1       # CV_WORKER_THREADS; per-module locks
QUEUE_MAX              = 8
WHISPER_MODEL          = "base"
WHISPER_COMPUTE        = "int8"
FACE_MATCH_THRESHOLD   = 0.50   # calibrate Day 0
FACE_INCONCLUSIVE      = 0.35   # calibrate Day 0
DEEPFAKE_THRESHOLD     = 0.70
DEEPFAKE_INCONCLUSIVE  = 0.50
YOLO_CONF              = 0.45
JWT_EXPIRY_HOURS       = 8
MODULE_TIMEOUTS        = {"image_verify":180,"face_match":180,
                          "video_scan":300,"audio_scan":300,
                          "genetic_screen":60,"identity_match":180,
                          "scene_describe":300,"scene_3d":300,
                          "text_scan":240,"forensic_timeline":180,
                          "evidence_fusion":300}
CAPTION_MODEL          = "Salesforce/blip-image-captioning-base"
CHAT_MODEL             = "Qwen/Qwen2.5-0.5B-Instruct"
DEMO_MODE              = "live"     # no replay fixtures; all results are computed
```

---

## Appendix C — Extended offline capability set (2026-11-30)

This appendix records work added after the original three-day plan. It does not
change the governance contract in §17: every output is decision support, never a
verdict, and no capability here performs 1:N identity search or a criminal
record lookup. The user explicitly chose **small local checkpoints** and a
**coarse monocular layout** rather than true 3D reconstruction.

### C.1 Registered modules

| Module | Modalities | Implementation | Honest boundary |
|---|---|---|---|
| `scene_describe` | IMAGE, VIDEO | BLIP captions on an image or 8 sampled frames, with JSON + Markdown artifacts | English-only; no identity, intent or continuity |
| `scene_3d` | VIDEO | YOLO detections projected to a camera-ground-plane sketch (1.6 m camera, 60° FOV, coarse class heights) | Heuristic, not photogrammetry, SfM or metrology |
| `text_scan` | DOC | Immutable pasted-text ingest, deterministic extraction, local Qwen summary | Pattern rules are Latin-script-biased; a script hint is reported, not a language verdict |
| `forensic_timeline` | all | Order case results and link observations within 5 s | Links have `confidence: null`; proximity is a lead |
| `evidence_fusion` | all | Modality matrix, complementary/time links, grounded local brief | Never merges identities or infers causation |

`identity_match` remains 1:1 and opt-in, applies to IMAGE, VIDEO and AUDIO, and
is separate from `face_match` and `genetic_screen`.

### C.2 New API surfaces

| Endpoint | Purpose |
|---|---|
| `POST /api/cases/{case_id}/text` | Paste a note; stored as immutable DOC evidence with SHA-256 and audit |
| `POST /api/cases/{case_id}/chat` | Local grounded answer with cited source results and a disclaimer |
| `GET /api/cases/{case_id}/timeline` | Case-wide event list and candidate time links |
| `POST /api/cctv/frames` | Single transient frame analysis; returns detections and frame SHA-256 |
| `WS /api/ws/cctv/{case_id}?token=...` | Token-authenticated frame stream; frames are never persisted |
| `GET /api/system/deployment` | Worker/thread/lock counters for CPU scale-out planning |
| `GET /api/system/modules` | Registry-derived module and modality whitelist |

Analysis requests accept `params`; `audio_scan` uses `language` and `translate`,
and the worker injects a read-only `case_events` digest into the two correlation
modules so a caller cannot spoof the case index.

### C.3 Worker and scaling

A bounded pool of `CV_WORKER_THREADS` daemon threads (default 1) replaces the
single worker. SQLite writes are serialised by one lock; calls into a given
model are serialised by a per-module lock, so different modules can run in
parallel without corrupting lazy torch/Whisper/YOLO singletons. A timed-out
pipeline is abandoned rather than killed — Python cannot safely kill a thread
mid-inference — and the leak is bounded by the module cap and logged. Horizontal
scale-out means multiple CPU instances against the shared vault, not GPU
offload.

### C.4 Multilingual scope

Whisper auto-detects speech language by default and accepts explicit
`language` / `translate` parameters. Qwen covers 29+ languages for grounded
chat and text summaries. BLIP captions are English-only. Deterministic
extractors report a script hint (Latin, Devanagari, CJK, Arabic, Cyrillic)
rather than claiming precise language identification.

### C.5 Verification evidence

- Unit tests: 86 passed, no model loads.
- Day 0 gate: 8/8 sections, `failures: none`; BLIP cold caption 13.2 s, Qwen
  cold answer 10.2 s. Both checkpoints are provisioned once with
  `local_files_only=True` inference afterwards.
- Smoke test: 13 real module runs plus a hash-stamped PDF in 137 s on this CPU.
- Frontend: `tsc --noEmit && vite build` passes.
- All provenance strings, limitation lists and decision-support labels are
  asserted in tests and surfaced in the UI, the PDF dossier and
  `GET /api/system/models`.

---

## Appendix D — Scalable forensic deployment (2026-11-30)

The user asked whether the backend could be built for real use with online
access allowed, then chose Docker Compose, self-hosted free models, all media
allowed, and **fast batch** CCTV rather than continuous streaming. This
appendix records the architecture delivered under those choices.

### D.1 Service topology

| Service | Responsibility | Scaling rule |
|---|---|---|
| `init` | Idempotent schema/custody-trigger bootstrap | Runs once before replicas start |
| `gateway` | Nginx public entry point and WebSocket upgrade | Single host port; load-balances API/stream replicas |
| `api` | Auth, custody, job creation, result/review/report APIs | Stateless; scale with request concurrency |
| `stream` | CCTV REST batches, WebSocket frames, chat/timeline read paths | Stateless; scale with camera count |
| `worker` | Runs analysis pipelines from the durable queue | Scale independently by CPU cores |
| `postgres` | System of record for jobs, custody, results, and audit | Single primary; backup is a separate concern |
| `redis` | Durable Stream notifications and dispatch acceleration | Notification loss is repaired from Postgres |

API replicas never run inference. Worker replicas claim jobs atomically with
`FOR UPDATE SKIP LOCKED`, so duplicate execution is prevented without a global
Python lock. A partial unique index prevents two API replicas from enqueueing
the same evidence/module pair. Stale `RUNNING` jobs are requeued with an audit
event after worker recovery.

### D.2 Deployment contract

- `CV_DATABASE_URL` switches the app from SQLite to Postgres. Postgres installs
  the same append-only audit and evidence-immutability triggers as SQLite.
- `CV_REDIS_URL` enables Redis Streams notifications. Postgres remains the
  source of truth, so Redis is an accelerator rather than a dependency for data
  integrity.
- `CV_WORKER_ENABLED=false` keeps API/stream replicas free of model memory.
  `CV_WORKER_THREADS` controls in-process module parallelism per worker pod.
  The worker has no HTTP healthcheck; only API, stream, and gateway are probed.
  Only the gateway binds a host port, so scaled replicas cannot collide on
  `0.0.0.0:8000`.
- `GET /api/system/deployment` reports mode, broker, database, worker id, queue
  depth, and active model locks.
- `POST /api/cctv/batches` accepts up to `CV_CCTV_MAX_FRAMES_PER_BATCH` (4)
  base64 frames, analyses them off the event loop, and writes one immutable JSON
  event per frame. Frames are never stored as originals.
- Model checkpoints are mounted from the host's `backend/weights` directory. No
  runtime model download or hosted inference call is performed.

See `DEPLOYMENT.md` for commands, environment variables, recovery behaviour,
and explicit limits.

### D.3 What this does and does not deliver

Delivered: durable jobs, multi-replica custody, atomic claims, independent API/
stream/worker scaling, recovery of interrupted jobs, shared artifact storage,
fast-batch CCTV, and honest deployment telemetry.

Not delivered: RTSP ingest, object tracking, true sub-second real-time
inference, autoscaling, Kubernetes manifests, S3/MinIO object storage,
photogrammetric 3D reconstruction, or court-defensible model validation. CPU
latency is unchanged by adding replicas; BLIP ~13–17 s, Qwen ~10–13 s, and
fusion ~72 s were measured on this host during verification.

### D.4 Verification evidence

- Unit tests: 86 passed, no model loads.
- Day 0 gate: 8/8 sections, `failures: none`; BLIP and Qwen stayed local.
- Smoke test: 13 real module runs plus a hash-stamped PDF in 207 s.
- Frontend: `tsc --noEmit && vite build` passes.
- `docker compose config --quiet` passes. The container image build could not
  be executed in this environment because the Docker Desktop Linux daemon was
  not running; this is recorded rather than claimed as verified.

---

*End of blueprint. Version 2.0 plan with the 2026-11-30 extended and deployment
appendices. Supersedes v1 in full where the two conflict.*
