# Crime Vision AI- Multimodal forensic analysis platform

| | |
|---|---|
| **Project** | Crime Vision AI |
| **Type** | Self-hosted multimodal forensic analysis platform |
| **Constraints** | CPU-only, local models, single-developer build, decision support only |
| **Status** | Working MVP with scalable deployment and CCTV analysis extensions |
| **Focus** | Practical forensic workflows, clear custody controls, and honest output limits |

Crime Vision AI is a self-hosted, CPU-only forensic decision-support workspace that stores evidence with a hash-first chain of custody, runs twelve specialist analysis modules, and turns their outputs into reviewable, cited leads rather than verdicts.

---

## 1. How to read this blueprint

This document describes the system that exists in the repository today. It is
not a future plan and not a marketing sheet. A reader who has never seen the
project should be able to answer four questions after reading it:

1. What problem does the project solve-
2. What technology was used, and why-
3. How do the pieces connect when the system is actually running-
4. What can the system honestly claim, and what must it not claim-

### 1.1 Plain-language glossary

| Term | Meaning in this project |
|---|---|
| **Case** | A folder-like record that groups evidence, jobs, results, reviews, and audit entries. |
| **Evidence** | An immutable original file or pasted note belonging to a case. Every item gets a SHA-256 hash. |
| **Original** | The byte-for-byte uploaded file. It is stored read-only and is never modified by analysis. |
| **Artifact** | A derived output such as an ELA image, spectrogram, caption JSON, or annotated frame. Artifacts never overwrite originals. |
| **Module / pipeline** | One analysis capability, such as `face_match` or `audio_scan`. Every module follows the same input/output contract. |
| **Job** | A durable database row representing one request to run one module on one evidence item. |
| **Result** | The persisted output of a finished job: label, confidence, metrics, provenance, limitations, and review state. |
| **Provenance** | A machine-readable statement of where a model or signal came from, such as `pretrained:` or `heuristic:`. |
| **Lead** | An investigative hint that requires human verification. In this project, every AI output is a lead. |
| **Chain of custody** | The combination of hashes, append-only audit logs, reviewer identity, and timestamps that shows what happened to evidence. |
| **Gateway** | Nginx, the only service exposed on the host port. It forwards browser traffic to API or stream replicas. |
| **Worker** | A separate process that claims jobs and runs the slow model inference away from web requests. |

### 1.2 Reading conventions

- **Figure** means an architecture diagram drawn in a code block so it remains
  readable in both Markdown and the printed PDF.
- **Module names** are written in `backticks` because they are also API values
  and database strings.
- **Limitations** are not fine print. They are part of the product contract and
  are shown in the UI, the PDF dossier, and the API.

> **Note.** The most defensible thing an evaluator can see is not a large
> model. It is the combination of immutable evidence, explicit provenance,
> human review, and honest limitations. Those are built into the architecture.

---

## 2. Problem, scope, and honest boundary

### 2.1 The problem

A forensic investigator may have images, CCTV clips, audio, notes, and DNA-like
tabular data. Traditional tools answer one narrow question each and usually do
not preserve a common custody trail. A general AI chat bot can sound confident
while hiding where an answer came from.

Crime Vision AI addresses that gap with one workspace where:

- evidence is hashed before it is parsed;
- different analysis modules produce the same shaped result;
- every result records its source model or deterministic method;
- an examiner marks results as `VERIFIED_LEAD` or `DISMISSED`;
- every upload, analysis, review, and export is audited;
- chat and fusion answers cite stored case results rather than invent facts.

### 2.2 What was delivered

| Area | Delivered capability | Honest label |
|---|---|---|
| Image screening | Synthetic-face classifier, Error Level Analysis, EXIF inspection | Synthetic-image and manipulation screening |
| Face comparison | SCRFD detection plus ArcFace 512-D embedding cosine similarity | 1:1 similarity decision support |
| Video/CCTV | Sampled-frame YOLO detections, fast batches, WebSocket frame checks | Object detection over sampled frames |
| Audio | Whisper transcription with timestamps, language options, spectral screen | Transcription plus signal-anomaly screening |
| Genetic screen | 41-locus pigmentation probability illustration | Synthetic-input educational screen |
| Extended AI | BLIP image captions (Salesforce/blip-image-captioning-base, local), coarse ground-plane layout, local Qwen chat/summary | Offline decision-support aids |
| Correlation | Case-wide timeline and cross-modality fusion brief | Leads with `confidence: null` |
| Identity demo | Consented 1:1 face/voice verification against one enrollment | Opt-in demo, not a record lookup |
| Deployment | Docker Compose with gateway, API, stream, worker, Postgres, Redis | Single-host scale-out by replicas |

### 2.3 What was deliberately not built

| Not built | Why this is an honest boundary |
|---|---|
| GPU inference / CUDA | The target machine is CPU-only; all runtime claims are CPU-only. |
| Continuous RTSP capture and tracking | The user chose fast batch CCTV. Frames are transient; no continuous server-side capture exists. |
| 1:N face gallery, watchlist, identity search | The schema and governance model intentionally contain no gallery or watchlist. |
| Real criminal-record lookup | The identity demo releases only a self-declared profile. |
| Court-defensible validated forensic model | Calibration is small and local; output is decision support, not expert evidence. |
| Photogrammetry or true 3D reconstruction | `scene_3d` is a coarse monocular ground-plane sketch with stated assumptions. |
| Cloud LLM or hosted inference | All runtime inference uses local checkpoints; no evidence is sent to an external API. |
| Kubernetes, autoscaling, object storage | Docker Compose is the agreed deployment target. |

> **Important distinction.** Setup may need network access to install packages
> and provision weights once. Runtime inference does not call a hosted model.

---

## 3. System architecture at a glance

The platform is a layered system. Each layer has one job and talks to the next
through a small, explicit interface.

**Figure 1 - High-level system architecture**

```
+-------------------------------------------------------------------+
|  Browser: React 18 + Vite + TypeScript + Tailwind                  |
|  Login | Cases | Evidence | Results | Chat | Timeline | Report     |
+-----------------------------+-------------------------------------+
                              | JWT Bearer + JSON / multipart
+-----------------------------v-------------------------------------+
|  Nginx gateway (host port 8000)                                    |
|  Routes /api/ws and /api/cctv to stream; everything else to API    |
+--------------+------------------------------+---------------------+
               |                              |
+--------------v--------------+   +------------v--------------------+
| api replicas                |   | stream replicas                 |
| auth, cases, evidence, jobs |   | CCTV frames/batches, WebSocket  |
| results, chat, timeline     |   | inference kept off event loop   |
+--------------+--------------+   +------------+--------------------+
               |                              |
+--------------v------------------------------v---------------------+
| Postgres: cases, evidence, jobs, results, audit, reviews           |
| Redis Stream: job notifications (Postgres remains source of truth) |
+-----------------------------+-------------------------------------+
                              | atomic claim (SKIP LOCKED)
                +-------------v--------------+
                | worker replicas            |
                | 12 registered modules      |
                +-------------+--------------+
                              |
                +-------------v--------------+
                | shared evidence vault      |
                | originals/ + artifacts/    |
                | shared local model cache   |
                +----------------------------+
```

### 3.1 Reading Figure 1

1. The browser never talks directly to Postgres, Redis, or a model.
2. The gateway is the only host-port listener, so replicas can scale without
   fighting over `0.0.0.0:8000`.
3. API replicas validate requests, enforce custody, and enqueue durable jobs.
4. Stream replicas handle CCTV traffic and keep slow inference off the async
   event loop.
5. Worker replicas claim jobs atomically and run the models.
6. Postgres is the system of record. Redis only accelerates dispatch.
7. The vault holds immutable originals and separate derived artifacts.

### 3.2 Local mode versus distributed mode

| Mode | Database | Queue | Worker | Intended use |
|---|---|---|---|---|
| **Local** | SQLite in WAL mode | In-process bounded queue | Threads inside the API process | Laptop, exam demo, one machine |
| **Distributed** | Postgres | Redis Streams notifications | Separate `worker` replicas | Docker Compose scale-out |

The same application code supports both. `CV_DATABASE_URL` selects Postgres and
`CV_REDIS_URL` enables Stream notifications. Governance rules - hash verification,
append-only audit, immutable originals - are enforced in both databases.

---

## 4. Working architecture: what happens when the app is used

### 4.1 Evidence upload and custody

1. The user logs in and receives an 8-hour JWT.
2. The browser posts a file or pasted text to the API.
3. The API computes SHA-256 **before parsing content**.
4. The original is written to `evidence_vault/originals/<hash-prefix>/<sha256>.<ext>`.
5. The extension comes from a MIME allowlist and content sniffing, not from the
   supplied filename. A `.txt` renamed to `.jpg` is rejected.
6. The database row stores the hash, size, MIME type, uploader, and timestamp.
7. An audit row records `EVIDENCE_UPLOADED`.
8. The file is made read-only on disk as defence in depth.
9. `GET /evidence/{id}/verify` re-hashes the bytes and returns `MATCH` or
   `MISMATCH`. A mismatch also produces an audit entry.

> **Why this matters.** Derived artifacts live under `artifacts/<evidence-id>/`.
> No module ever writes back to an original. That separation is what makes the
> hash check meaningful.

### 4.2 Analysis job lifecycle

**Figure 2 - Durable job flow**

```
Browser        API          Postgres       Redis        Worker        Vault
   |            |              |             |             |            |
   | POST /analyze               |             |             |            |
   |----------->|              |             |             |            |
   |            | insert QUEUED job            |             |            |
   |            |------------->|             |             |            |
   |            | notify job id              |             |            |
   |            |--------------------------->|             |            |
   | 202 job_ids|              |             |             |            |
   |<-----------|              |             |             |            |
   |            |              |      claim via            |            |
   |            |              |<---- SKIP LOCKED ---------|            |
   |            |              |             |        run pipeline      |
   |            |              |             |-------------->| read      |
   |            |              |             |             |----------->|
   |            |              |             |        write artifact    |
   |            |              |             |             |<-----------|
   |            | result + DONE job           |             |            |
   |            |<-------------|             |             |            |
   | poll /jobs |              |             |             |            |
   |----------->|              |             |             |            |
```

Important details:

- A job moves `QUEUED ' RUNNING ' DONE` or `FAILED`; the error text is stored.
- A partial unique index prevents two API replicas from enqueueing the same
  evidence/module pair twice.
- Each module runs under a timeout. In distributed mode, stale `RUNNING` jobs
  are requeued with an audit event after recovery. In local SQLite mode an
  interrupted job is marked `FAILED("interrupted")`; the durable requeue path is
  a Postgres feature.
- Module calls are serialized by per-module locks. Different modules may run in
  parallel; the same model is never entered concurrently inside one process.
- The UI polls job status and renders results only after a terminal state.

### 4.3 Chat, timeline, and fusion flow

These capabilities read persisted results rather than raw evidence:

1. The API loads only results from the requested case.
2. It builds a read-only digest with result IDs, module names, labels, and short
   summaries.
3. `forensic_timeline` orders events and links observations within a five-second
   window. Link confidence is explicitly `null`: proximity is a lead, not a
   calibrated probability.
4. `evidence_fusion` builds a modality matrix and a local Qwen brief with source
   IDs. It never merges identities and never infers causation.
5. `POST /cases/{case_id}/chat` grounds Qwen in the same case digest, returns a
   source list, keeps chat history bounded, and always includes a disclaimer.

> **Anti-hallucination rule.** If a case result is not in the database, it is
> not available to the answer. The model is not asked to remember or invent it.

### 4.4 CCTV flow

**Figure 3 - Fast-batch CCTV path**

```
Camera export / uploaded frame(s)
              |
              v
POST /api/cctv/frames or /api/cctv/batches
              |
              v
stream replica validates JWT + case + limits
              |
              v
YOLO inference in a worker thread (not the event loop)
              |
              +--> transient frame response (never stored as original)
              |
              +--> one immutable derived JSON event per batch frame
              |
              v
case timeline / result inspector / WebSocket client
```

- Batches are bounded by `CV_CCTV_MAX_FRAMES_PER_BATCH` (default 4).
- Frames are not persisted as evidence originals. Derived JSON events are.
- WebSocket connections require a token; frames sent over the socket are
  transient.
- This is fast batch analysis, not continuous capture, RTSP ingest, tracking, or
  backpressure management.

### 4.5 Report flow

1. The API collects evidence hashes, results, review states, and audit metadata.
2. ReportLab renders a hash-stamped PDF dossier.
3. The PDF is stored as a derived artifact and audited.
4. It is a dossier for review, not a digitally signed legal document.

---

## 5. Technology stack: purpose and relationships

### 5.1 Stack map

| Layer | Technology | Purpose in this project | Relationship to other layers |
|---|---|---|---|
| Client | React 18, Vite, TypeScript, Tailwind CSS | Builds the login, case workspace, result cards, chat, timeline, and deployment views | Calls the FastAPI JSON API; polls jobs; opens WebSocket frames |
| Public entry | Nginx 1.27 Alpine | Single host port, reverse proxy, WebSocket upgrade, load balancing | Forwards `/api/ws` and `/api/cctv` to `stream`, all else to `api` |
| Web API | FastAPI, Uvicorn, Pydantic, Pydantic Settings | HTTP routing, validation, OpenAPI docs, async WebSocket support | Enforces custody, writes jobs, reads results, publishes Redis notifications |
| Security | PyJWT, bcrypt | Bearer-token auth and password hashing | Protects every route except login, health, and API index |
| Persistence | SQLAlchemy 2.x, SQLite WAL, PostgreSQL 16 | Stores cases, evidence, jobs, results, reviews, and append-only audit rows | SQLite for local mode; Postgres for multi-replica mode |
| Dispatch | Redis 7 Streams | Carries job notifications between API and workers | Postgres remains source of truth; missed notifications are repaired from DB |
| Inference host | Python worker service, bounded threads | Claims jobs and runs slow pipelines away from web requests | Uses per-module locks and shared model cache |
| Vision utilities | OpenCV, Pillow, NumPy, SciPy, Matplotlib | Decode, resize, crop, ELA, spectrogram, plots, artifact rendering | Feeds model inputs and produces visual artifacts |
| Face stack | InsightFace SCRFD + ArcFace, ONNX Runtime CPU | Detect faces and compute 512-D 1:1 similarity embeddings | Shared by `image_verify`, `face_match`, `identity_match` |
| Object stack | Ultralytics YOLOv8n, COCO weights, research weapon checkpoint | Detect people/objects and coarse layout cues | Shared by `video_scan`, `scene_3d`, CCTV frame checks |
| Speech stack | faster-whisper / CTranslate2, SpeechBrain ECAPA-TDNN | Transcribe speech; embed voice for consented 1:1 verification | Whisper feeds `audio_scan`; ECAPA feeds `identity_match` only |
| Language/vision models | Transformers, BLIP, Qwen2.5-0.5B-Instruct | Local image captions and grounded text answers | BLIP feeds `scene_describe`; Qwen feeds `text_scan`, chat, fusion |
| Reports | ReportLab | Hash-stamped PDF dossier | Reads database state; writes artifact to vault |
| Tests | pytest, httpx | API, integrity, module, deployment, and recovery checks | Runs without loading heavy models where possible |
| Packaging | Docker Compose, multi-stage Dockerfile, CPU PyTorch wheels | Reproducible local and multi-replica deployment | Builds React assets, installs CPU backend, mounts shared vault/weights, and forces Hugging Face offline mode at runtime |

### 5.2 Backend dependencies and why they exist

Exact resolved versions are recorded in `backend/requirements.lock.txt` where
present. Direct requirements are in `backend/requirements.txt`; container
requirements are in `backend/requirements-docker.txt`.

| Package | Locked / declared version | Why it is here |
|---|---|---|
| `fastapi` | `0.165.0` | Defines the REST API, WebSocket route, dependency injection, and OpenAPI docs. |
| `uvicorn[standard]` | `0.55.0` | Serves the ASGI app in `api` and `stream` replicas. |
| `pydantic`, `pydantic-settings` | `2.14.4`, `2.16.3` | Validates request/response shapes and loads `CV_*` environment settings. |
| `sqlalchemy` | `2.1.9` | ORM and session management for SQLite/Postgres. |
| `psycopg[binary]` | `>=3.1` | PostgreSQL driver for distributed mode. |
| `redis` | `>=5.0` | Redis Stream client for job notifications. |
| `PyJWT`, `bcrypt` | `2.15.1`, `5.0.0` | Token creation and password hashing without deprecated wrappers. |
| `python-multipart`, `python-dotenv` | `0.0.34`, `1.2.4` | Multipart uploads and local `.env` loading. |
| `torch`, `torchvision`, `torchaudio` | `2.15.0`, `0.29.2`, `2.11.1` | CPU tensors for the image classifier, ECAPA voice model, and Transformers/Qwen models. All three must come from the CPU wheel index so chat does not load CUDA libraries. |
| `onnxruntime` | `1.32.0` | CPU execution for SCRFD, ArcFace, YOLO ONNX paths, and the weapon detector. |
| `insightface` | `2.1` | Supplies the `buffalo_l` detector/embedder package interface. |
| `opencv-python`, `pillow`, `numpy` | `5.1.0.95`, `13.0.0`, `2.4.6` | Image/video decode, pixel operations, crops, ELA, and plots. Containers use `opencv-python-headless`. |
| `faster-whisper` | `1.2.1` | CPU-optimized Whisper transcription via CTranslate2 int8. |
| `ultralytics` | `8.4.220` | YOLOv8n loading/evaluation; inference runs locally on CPU. |
| `transformers` | `5.24.1` | BLIP processor/model and Qwen tokenizer/model interfaces. |
| `speechbrain` | `1.0.3` | Official ECAPA-TDNN speaker embedding used by the 1:1 identity demo. |
| `reportlab`, `matplotlib` | `5.1.2`, `3.11.2` | PDF dossier and charts. |
| `pytest`, `httpx` | `9.2.0`, `0.29.0` | Automated tests and in-process HTTP calls. |

### 5.3 Frontend dependencies and why they exist

| Package | Version | Purpose |
|---|---|---|
| `react`, `react-dom` | `^18.3.1` | Component rendering and client-side UI state. |
| `react-router-dom` | `^6.26.2` | Login, case dashboard, workspace, and report routes. |
| `typescript` | `^5.6.2` | Compile-time checks for API types and props. |
| `vite`, `@vitejs/plugin-react` | `^5.4.8`, `^4.3.2` | Fast dev server and optimized production build. |
| `tailwindcss`, `postcss`, `autoprefixer` | `^3.4.13`, `^8.4.47`, `^10.4.20` | Utility CSS styling without a component library. |

There is no Redux, React Query, or UI component kit. A small `fetch` wrapper and
a polling hook are enough for this application size.

### 5.4 Deployment stack

| Component | Image / setting | Purpose |
|---|---|---|
| `gateway` | `nginx:1.27-alpine` | Only host-port listener; WebSocket upgrade; balances `api` and `stream`. |
| `api` | Built from project `Dockerfile` | Auth, custody, job creation, results, chat, timeline, reports. |
| `stream` | Built from project `Dockerfile` | CCTV REST batches and WebSocket frame analysis. |
| `worker` | Built from project `Dockerfile` | Runs `python -m app.worker_service`; no HTTP healthcheck. |
| `postgres` | `postgres:16-alpine` | Durable system of record for multi-replica deployment. |
| `redis` | `redis:7-alpine` | Append-only Stream notifications; `noeviction` policy. |
| `init` | Built from project `Dockerfile` | One-shot schema and trigger bootstrap before replicas start. |
| `seed` | `demo` profile | Seeds demo users/cases via `backend/scripts/seed.py`. |

---

## 6. Model architecture: a pipeline of specialists

### 6.1 There is no single mega-model

A common mistake is to imagine one large AI model that accepts all evidence and
produces a verdict. This project does the opposite. It keeps several small,
understandable specialists behind one result contract.

**Figure 4 - Shared model bus and result envelope**

```
                     +---------------------------+
                     | Evidence / pasted text    |
                     +-------------+-------------+
                                   |
              +--------------------+--------------------+
              |                    |                    |
        image / frame         audio / speech        text / results
              |                    |                    |
     +--------v--------+   +-------v--------+   +--------v--------+
     | SCRFD faces     |   | Whisper ASR    |   | case digest      |
     | YOLO objects    |   | ECAPA voice    |   | deterministic    |
     | BLIP image captions (Salesforce/blip-image-captioning-base, local)   |   +-------+--------+   | rules            |
     +--------+--------+           |            +--------+--------+
              |                    |                     |
     +--------v--------+   +-------v--------+   +--------v--------+
     | ArcFace / ELA / |   | 1:1 identity   |   | Qwen grounded    |
     | research YOLO   |   | verification   |   | summary / chat   |
     +--------+--------+   +-------+--------+   +--------+--------+
              +--------------------+--------------------+
                                   |
                        +----------v-----------+
                        | ModuleResult envelope|
                        | label, confidence,   |
                        | outputs, provenance, |
                        | limitations, warnings|
                        +----------------------+
```

### 6.2 The common result envelope

Every module returns the same shape. This is what makes heterogeneous models
look like one coherent platform.

```json
{
  "module": "face_match",
  "label": "MATCH",
  "confidence": 0.71,
  "outputs": {"cosine": 0.71, "thresholds": {"match": 0.50, "inconclusive": 0.35}},
  "model": {"name": "arcface-r50-buffalo_l", "provenance": "pretrained:deepinsight/insightface@buffalo_l"},
  "runtime": {"device": "cpu", "latency_ms": 1390},
  "limitations": ["Similarity is not identity; thresholds are locally calibrated."],
  "warnings": []
}
```

`confidence` may be `null` when no honest number exists. The UI renders that as
`n/a`, never as `0%`.

### 6.3 Specialist models and their purpose

| Model / method | Purpose | Reused by | Honest boundary |
|---|---|---|---|
| **SCRFD** (from `buffalo_l`) | Find face boxes and aligned crops | `image_verify`, `face_match`, `identity_match` | Detector only; it does not identify anyone. |
| **ArcFace ResNet-50** (`w600k_r50`, 512-D) | Convert a face crop into an embedding for 1:1 cosine comparison | `face_match`, `identity_match` | No gallery, no 1:N search; similarity is not identity. |
| **Synthetic-image classifier** (`CodyNeo/glass_fine_tuned_deepfake_detection`) | Score whether a face looks GAN-generated | `image_verify` | Selected on four local fixtures; not a general deepfake detector. |
| **Error Level Analysis + EXIF** | Deterministic compression and metadata signals | `image_verify` | Indicative only; defeated by recompression; not proof of editing. |
| **YOLOv8n COCO** | Detect common objects such as person, car, scissors, baseball bat | `video_scan`, `scene_3d`, CCTV routes | Sampled frames only; no tracking or continuity. |
| **Research weapon YOLO** | Nine-class object-of-interest screen | `video_scan` | Research-only, unverified licence/consent, gated at held-out mAP50  0.40. |
| **faster-whisper `base` int8** | Speech-to-text with timestamps and language options | `audio_scan` | Transcription is not speaker identity and not deepfake detection. |
| **Spectral heuristic** | High-frequency energy, flatness, and band discontinuity screen | `audio_scan` | Heuristic score, not a trained synthetic-speech classifier. |
| **SpeechBrain ECAPA-TDNN** | 192-D voice embedding for consented 1:1 verification | `identity_match` | One enrolled subject only; ONNX export rejected after false accepts. |
| **BLIP image-captioning-base** | English captions for images or sampled frames | `scene_describe` | English-only; no identity, intent, or continuity. |
| **Qwen2.5-0.5B-Instruct** | Grounded summaries, chat, and fusion briefs | `text_scan`, chat endpoint, `evidence_fusion` | Local 0.5B model; 29+ language hint, not a forensic authority. |
| **HIrisPlex-S effect-direction heuristic** | 41-locus pigmentation probability illustration | `genetic_screen` | Not published coefficients; synthetic input only; not real casework. |
| **Deterministic timeline/fusion rules** | Order results and link nearby observations | `forensic_timeline`, `evidence_fusion` | Links carry `confidence: null`; no causal inference. |

### 6.4 Calibration and decision thresholds

| Signal | Current setting | Meaning |
|---|---|---|
| Synthetic-face classifier | `>= 0.70` suspected, `0.50-0.70` inconclusive | Measured synthetic fixtures `0.951/0.974`, real fixtures `0.359/0.467`. |
| Face 1:1 cosine | `>= 0.50` match, `0.35-0.50` inconclusive | Same-subject local samples `0.754-0.809`; unrelated `-0.025-0.002`. |
| Voice 1:1 cosine | `>= 0.50` match, `0.35-0.50` inconclusive | Same-speaker `0.622-0.739`; unrelated `0.026-0.146`. |
| COCO object confidence | `>= 0.45` | Standard reporting gate for objects of interest. |
| Research weapon confidence | `>= 0.50` | Screening only; deployment uses 512 px with test-time augmentation. |
| Spectral anomaly | `>= 0.65` | Heuristic flag, not a trained detector. |

These numbers are demonstration settings with local measurements. They are not
population-level forensic validation.

### 6.5 Provenance vocabulary

| Provenance prefix | Interpretation |
|---|---|
| `pretrained:` | Published checkpoint used locally, with repository or license detail where recorded. |
| `heuristic:` | Deterministic signal processing or hand-set rules; no learned classifier. |
| `deterministic:` | Reproducible database/index logic, such as the case timeline. |
| `enrolled:1v1-demo-consented` | Opt-in comparison against one self-declared enrollment. |
| `trained:weapons_v1-research-only-unverified` | Research checkpoint; gated but not validated for forensic use. |

Provenance is shown in the result card, returned by `GET /api/system/models`, and
written into the PDF dossier.

---

## 7. Analysis module catalog

`backend/app/pipelines/registry.py` registers twelve modules. Imports are lazy,
so starting the API does not load torch, ONNX Runtime, or Whisper.

| Module | Input | Core stack | Main output |
|---|---|---|---|
| `image_verify` | IMAGE | classifier + ELA + EXIF | Synthetic/manipulation screening |
| `face_match` | IMAGE | SCRFD + ArcFace | 1:1 similarity |
| `video_scan` | VIDEO | YOLO + research YOLO | Object timeline |
| `action_scan` | VIDEO | Optical-flow motion cues + YOLO context | Heuristic motion/action cues (decision support) |
| `audio_scan` | AUDIO | Whisper + spectral heuristic | Transcript and anomaly screen |
| `genetic_screen` | DNA CSV | deterministic scoring | Pigmentation probabilities |
| `identity_match` | IMAGE/VIDEO/AUDIO | ArcFace + ECAPA | Consented 1:1 profile release |
| `scene_describe` | IMAGE/VIDEO | BLIP | English captions |
| `scene_3d` | VIDEO | YOLO + ground-plane math | Coarse layout sketch |
| `text_scan` | DOC | deterministic extraction + Qwen | Summary and patterns |
| `forensic_timeline` | All modalities | deterministic case index | Ordered events and time links |
| `evidence_fusion` | All modalities | matrix + Qwen | Cross-modal brief |

### 7.1 The original five modules

- **`image_verify`**: detects up to three faces, scores each for synthetic
  appearance, computes an ELA overlay, reads EXIF, and writes visual artifacts.
  Limitation: GAN-trained classifier, not general manipulation detection.
- **`face_match`**: detects and aligns faces, computes L2-normalized ArcFace
  embeddings, and reports cosine similarity with explicit thresholds.
  Limitation: one-to-one only; not identity proof.
- **`video_scan`**: samples at most 60 seconds and 12 frames, runs COCO YOLO and
  the gated research detector, writes a timeline and annotated keyframes.
  Limitation: no tracking or continuous capture.
- **`audio_scan`**: transcribes with faster-whisper (which handles its own
  speech resampling), decodes a 48 kHz signal for spectral features, renders
  waveform/spectrogram, and reports a heuristic anomaly score.
  Limitation: transcription confidence is not fabricated; `confidence` is `null`.
- **`genetic_screen`**: validates 41 rsIDs, enforces dependency rules, and
  returns eye/hair/skin distributions.
  Limitation: synthetic examples only; illustrative, not real forensic genetics.

### 7.2 Extended modules

- **`identity_match`**: requires explicit enrollment with consent files and
  reference media. Face and voice channels are reported separately; a
  self-declared demo profile is released only when all applicable channels pass.
- **`scene_describe`**: BLIP image captions (Salesforce/blip-image-captioning-base, local) an image or eight sampled video frames and
  writes JSON plus Markdown artifacts. English-only.
- **`scene_3d`**: projects sampled YOLO boxes onto a ground plane using a 1.6 m
  camera height and 60 deg field of view. It produces an SVG-style sketch with
  assumptions, not measured 3D geometry.
- **`text_scan`**: stores pasted text as immutable DOC evidence with SHA-256,
  extracts deterministic patterns, and asks local Qwen for a bounded summary.
- **`forensic_timeline`**: orders completed results and links events within a
  five-second window. Links are leads with `confidence: null`.
- **`evidence_fusion`**: builds a modality matrix and a grounded brief with
  source IDs. It never merges identities or infers causation.

### 7.3 Shared dependency relationships

| Shared resource | Modules that depend on it | Why sharing matters |
|---|---|---|
| SCRFD detector | `image_verify`, `face_match`, `identity_match` | Identical crop geometry; one checkpoint loaded once. |
| ArcFace embedding | `face_match`, `identity_match` | Same 512-D scale and threshold family. |
| YOLO detector | `video_scan`, `scene_3d`, CCTV routes | One object vocabulary feeds timeline, layout, and frame checks. |
| Qwen model | `text_scan`, chat endpoint, `evidence_fusion` | One local language model for grounded text, with bounded context. |
| Case result index | `forensic_timeline`, `evidence_fusion`, chat | Correlation reads stored results; callers cannot spoof the index. |
| Evidence vault | all evidence-based modules | Originals are read-only; artifacts are written to a separate tree. |

---

## 8. Data model, custody, and review

### 8.1 Entity relationships

**Figure 5 - Data relationships**

```
users 1 --------* cases
  |                 |
  |                 +--* evidence --------* analysis_jobs
  |                          |                    |
  |                          |                    +--1 analysis_results
  |                          |                             |
  +--------------------------+-----* audit_logs <----------+
                                   |
                           append-only action log

evidence.sha256_hash  --> vault/originals/<prefix>/<hash>.<ext>
analysis_results      --> vault/artifacts/<evidence-id>/...
review fields         --> reviewer user id + reviewed_at timestamp
```

### 8.2 Core tables

| Table | Responsibility |
|---|---|
| `users` | Accounts, password hashes, and two roles: `ADMIN`, `EXAMINER`. |
| `cases` | Case number, title, summary, status, lead officer, timestamps. |
| `evidence` | Modality, original filename, stored path, MIME, size, SHA-256, uploader. |
| `analysis_jobs` | Durable module execution state and error text. |
| `analysis_results` | Result envelope, review status, reviewer, review timestamp, artifact path. |
| `audit_logs` | Append-only record of uploads, analyses, reviews, exports, and integrity events. |

Audit rows are protected by database triggers in both SQLite and Postgres: an
`UPDATE` or `DELETE` on `audit_logs` is aborted. This is stronger than relying on
application code alone.

### 8.3 Review states

| State | Meaning |
|---|---|
| `PENDING_REVIEW` | Default state for a generated lead. |
| `VERIFIED_LEAD` | An examiner accepted it as worth follow-up; reviewer and time are stored. |
| `DISMISSED` | An examiner rejected it as a lead; reviewer and time are stored. |

The system never has a state called `CONFIRMED_IDENTITY` or `GUILTY`. That is a
deliberate architectural choice.

---

## 9. API surface

All routes are prefixed with `/api` unless noted. Most require
`Authorization: Bearer <jwt>`; login, health, and the API index do not.

| Group | Endpoint | Purpose |
|---|---|---|
| Auth | `POST /auth/login` | Exchange email/password for an 8-hour JWT |
| Auth | `GET /auth/me` | Current user |
| Cases | `GET/POST /cases` | List or create cases |
| Cases | `GET/PATCH /cases/{case_id}` | Read or update one case |
| Cases | `GET /cases/{case_id}/audit` | Read the case audit trail |
| Evidence | `POST /cases/{case_id}/evidence` | Multipart upload; hash on ingest |
| Evidence | `POST /cases/{case_id}/text` | Paste text as immutable DOC evidence |
| Evidence | `GET /evidence/{id}` | Metadata including SHA-256 |
| Evidence | `GET /evidence/{id}/file` | Authenticated original download |
| Evidence | `GET /evidence/{id}/verify` | Re-hash and compare with stored hash |
| Evidence | `GET /evidence/{id}/artifacts/{name}` | Derived artifact download |
| Analysis | `POST /analyze` | Create durable jobs |
| Analysis | `POST /analyze/live` | Force live inference rather than fixture replay |
| Analysis | `GET /jobs/{id}`, `GET /jobs` | Job status |
| Analysis | `GET /cases/{case_id}/results` | Results grouped by case |
| Analysis | `GET /results/{id}` | One result |
| Analysis | `PATCH /results/{id}/review` | Set `VERIFIED_LEAD` or `DISMISSED` |
| Intelligence | `POST /cases/{case_id}/chat` | Grounded local Qwen answer with sources |
| Intelligence | `GET /cases/{case_id}/timeline` | Case-wide events and time links |
| Intelligence | `POST /cctv/frames` | Single transient frame analysis |
| Intelligence | `POST /cctv/batches` | Bounded fast-batch analysis |
| Intelligence | `WS /ws/cctv/{case_id}` | Token-authenticated frame WebSocket |
| Reports | `POST /cases/{case_id}/report` | Build hash-stamped PDF dossier |
| Reports | `GET /cases/{case_id}/report/{artifact_id}` | Download the dossier |
| System | `GET /health` | Liveness and dependency check |
| System | `GET /system/models` | Model inventory and measured latency |
| System | `GET /system/weights` | Provisioning state of local weights |
| System | `GET /system/modules` | Registry-derived module whitelist |
| System | `GET /system/deployment` | Mode, broker, database, queue depth, locks |

---

## 10. Repository map: where each technology lives

```
crime-vision-ai/
""" BLUEPRINT.md                  # this explainer
""" DECISIONS.md                  # measured decisions and honesty record
""" DEPLOYMENT.md                 # Compose commands and limits
""" docker-compose.yml            # gateway/api/stream/worker/postgres/redis
""" Dockerfile                    # Node build + Python 3.11 CPU runtime
""" deploy/nginx.conf             # public routing and WebSocket upgrade
""" backend/
"   """ app/
"   "   """ main.py               # FastAPI factory, SPA serving, lifespan
"   "   """ config.py             # CV_* settings, thresholds, caps
"   "   """ db.py                 # SQLite/Postgres engine and triggers
"   "   """ models.py/schemas.py  # ORM tables and Pydantic shapes
"   "   """ security.py           # JWT, bcrypt, SHA-256 helpers
"   "   """ worker.py             # claims, locks, timeouts, recovery
"   "   """ worker_service.py     # standalone distributed worker entry
"   "   """ pipelines/            # 12 modules + registry + context
"   "   """" routers/              # auth, cases, evidence, analyze,
"   "                             # intelligence, reports, system
"   """ identity/                 # opt-in enrollment and calibration notes
"   """ fixtures/                 # synthetic demo media and results
"   """ weights/                  # local checkpoints, gitignored
"   """ evidence_vault/           # originals + artifacts, gitignored
"   """ datasets/                 # research-only training data, separate
"   """ scripts/                  # seed, Model validation gate, calibration, PDF tools
"   """" tests/                    # pytest suite
"""" frontend/
    """ src/api/                  # typed fetch client
    """ src/hooks/                # polling
    """ src/components/           # result cards, badges, review controls
    """" src/pages/                # login, cases, workspace, reports
```

---

## 11. Deployment and scaling

### 11.1 Commands (Windows `cmd`)

```bat
cd /d "D:\D DRIVE DATA\My Projects\Crime Vision AI"
copy .env.example .env
docker compose down --remove-orphans
docker compose up -d --build
docker compose ps
```

Seed demo users and cases:

```bat
docker compose --profile demo run --rm seed
```

Scale independent services:

```bat
docker compose up -d --build --scale api=2 --scale worker=3 --scale stream=2
```

Open the app:

```bat
start http://localhost:8000
```

### 11.2 Deployment figure

**Figure 6 - Distributed deployment topology**

```
                    Browser
                       |
              host port :8000 (CV_API_PORT)
                       |
                +------v------+
                | nginx gateway|
                +--+-------+--+
         /api/ws,/cctv |       | all other routes
              +--------v-+   +v-----------+
              | stream xN |   | api xN     |
              +-----+----+   +-----+------+
                    |              |
                    +------+-------+
                           |
             +-------------v--------------+
             | Postgres (system of record)|
             | Redis Stream (notify only) |
             +-------------+--------------+
                           |
                    +------v-------+
                    | worker xN    |
                    +------+-------+
                           |
             +-------------v--------------+
             | shared vault + weights     |
             +----------------------------+
```

### 11.3 Scaling rules

| Service | Scale by | Rule |
|---|---|---|
| `api` | Request concurrency | Stateless; no model memory; `CV_WORKER_ENABLED=false` |
| `stream` | CCTV frame/batch volume | Stateless; inference runs in worker threads, not the event loop |
| `worker` | Available CPU cores | `CV_WORKER_THREADS` controls per-replica module parallelism |
| `postgres` | Vertical backup/HA plan | Single primary in this Compose target |
| `redis` | Vertical | Notifications only; data loss degrades speed, not custody |
| `gateway` | Usually one | Only host-port listener; avoids replica port collisions |

### 11.4 Why the gateway was added

An earlier Compose version published port 8000 from both `api` and `stream`.
Scaling them produced:

```text
Bind for 0.0.0.0:8000 failed: port is already allocated
```

The fix is architectural: replicas use internal `expose: 8000`, and only Nginx
binds the host port. Also, the shared image healthcheck was removed because a
worker does not serve HTTP. Healthchecks now apply only to API, stream, and
gateway; the worker explicitly disables them.

### 11.5 Recovery behaviour

| Failure | Local SQLite mode | Distributed Compose mode |
|---|---|---|
| API restart | Jobs remain in DB; interrupted `RUNNING` jobs are marked failed | Same, and stale jobs are requeued with audit |
| Worker crash | In-process worker stops with API | Another worker claims stale job via `SKIP LOCKED` |
| Redis unavailable | Not used | API still writes jobs; dispatch slows and repairs from Postgres |
| Duplicate job request | Application checks | Partial unique index plus application checks |
| Replica port conflict | Not applicable | Prevented by gateway-only host binding |
| Worker marked unhealthy | Not applicable | Prevented by disabled worker healthcheck |

### 11.6 Deployment limits

- Adding replicas increases throughput, not single-job speed.
- CPU latency is unchanged: BLIP image captions (Salesforce/blip-image-captioning-base, local), Qwen answers, and fusion remain slow.
- No RTSP ingest, tracking, autoscaling, Kubernetes, or S3/MinIO is provided.
- The evidence vault is a shared Compose volume; production backup is a separate
  concern that must be designed before real deployment.

---

## 12. Verification record

| Check | Result | What it proves |
|---|---|---|
| `pytest` from `backend/` | **81 passed** | API, integrity, module, deployment, and recovery behaviour |
| Model validation (`validate_models.py`) | **8/8 sections, failures: none** | Local weights load and produce expected outputs on CPU |
| Smoke test | **13 module runs + PDF**, about 207 s | Real pipelines run end to end on this CPU |
| Frontend | `tsc --noEmit && vite build` passes | TypeScript and production bundle are valid |
| Compose | `docker compose config --quiet` passes | Service definitions and environment interpolation are valid |
| Deployment observation | Gateway, API, stream, Postgres, Redis healthy; worker running | Fixed port and healthcheck defects are resolved |
| Seed path | `backend/scripts/seed.py` used by the `seed` service | Docker and local seed commands point to the real script |

> **Boundary.** A healthy Compose configuration is not the same as a validated
> forensic product. The system is a working decision-support prototype.

---

## 13. Evaluator guide

### 13.1 Five-minute walkthrough

| Time | What to show | What to say |
|---|---|---|
| 0:00 | Login and case list | "One workspace replaces disconnected tools; access is JWT and role-based." |
| 0:30 | Evidence tab and SHA-256 | "The hash is computed before parsing; originals are immutable." |
| 1:00 | Verify integrity | "`MATCH` proves bytes are unchanged; a byte flip gives `MISMATCH` and an audit row." |
| 1:30 | Run analysis | "A durable job row is claimed by a worker; the UI polls status." |
| 2:00 | Image card | "The label, confidence, provenance, and limitations are always shown together." |
| 2:30 | Chat and timeline | "Answers are grounded in stored case results and include source IDs." |
| 3:00 | CCTV batch or frame check | "Fast batch analysis only; no RTSP, tracking, or continuous capture." |
| 3:30 | Review control | "An examiner records `VERIFIED_LEAD`; the system never returns a verdict." |
| 4:00 | Deployment panel | "API, stream, and worker scale independently; Postgres is the source of truth." |
| 4:30 | PDF dossier | "The report is hash-stamped and includes disclaimers, not a legal signature." |

### 13.2 Likely questions and short answers

**Q: Why CPU-only-**
A: The target machine has no GPU. Every model and threshold is measured on CPU,
and the architecture avoids pretending that GPU validation exists.

**Q: Is this real-time CCTV-**
A: No. It is fast batch and WebSocket frame checking with bounded input. This was
an explicit scope choice.

**Q: Does face matching identify a suspect-**
A: No. It computes 1:1 cosine similarity for human review. There is no gallery,
watchlist, or 1:N search.

**Q: Why both Postgres and Redis-**
A: Postgres stores durable truth. Redis only carries notifications so workers
wake quickly. If Redis loses a message, Postgres still holds the job.

**Q: Why a gateway-**
A: It gives the browser one stable port and lets API/stream replicas scale
without host-port conflicts. It also handles WebSocket upgrades.

**Q: What does `scene_3d` actually reconstruct-**
A: A coarse ground-plane layout from sampled detections. It is explicitly not
photogrammetry, SfM, or measurement.

**Q: What happens if a worker dies-**
A: In distributed mode the job row remains in Postgres and a stale `RUNNING` job
is requeued with an audit event. Local SQLite mode fails the interrupted job
rather than silently replaying it.

**Q: Can this be used in court-**
A: Not as validated forensic evidence. It is decision support for examination
and triage; qualified humans remain the decision-makers.

**Q: Is the chat a general-purpose cloud assistant-**
A: No. It is a local 0.5B Qwen model grounded in the current case database with
a source list and disclaimer.

**Q: Why are limitations shown in the product-**
A: Because hiding uncertainty is the easiest way to turn a useful prototype into
a misleading claim. Limitations are part of the result contract.

---

## 14. Governance, ethics, and claim discipline

### 14.1 Non-negotiable rules

1. Every output is a lead requiring human review.
2. Originals are immutable; SHA-256 is computed on ingest.
3. Derived artifacts are stored separately and never overwrite originals.
4. Audit rows are append-only at the database trigger level.
5. Provenance is mandatory on every result.
6. Real biometric or genetic evidence is not used in demo fixtures.
7. Identity is 1:1 and opt-in only; no gallery, watchlist, or record lookup.
8. Runtime inference is local; no evidence is sent to a cloud LLM.
9. Language coverage is explicit: Whisper auto-detect, Qwen 29+, BLIP English-only.
10. Thresholds and their small calibration sets are disclosed.

### 14.2 Claims to avoid

| Do not say | Say instead |
|---|---|
| "GPU-accelerated platform" | "CPU-only, self-hosted decision-support platform" |
| "Real-time CCTV surveillance" | "Fast-batch CCTV and transient frame analysis" |
| "Weapon detection" | "Object-of-interest screening with a research-only detector" |
| "Deepfake detection" | "Synthetic-face and manipulation screening" |
| "Identity verification of suspects" | "1:1 similarity review against one consented enrollment" |
| "Court-defensible forensic result" | "Investigative lead requiring qualified human review" |
| "Signed PDF dossier" | "Hash-stamped PDF dossier" |
| "Cloud AI assistant" | "Local Qwen grounded in stored case results" |

---

## 15. Roadmap and final limitations

### 15.1 Delivered after the original plan

| Item | Status |
|---|---|
| BLIP scene captions | Delivered locally, English-only |
| Local Qwen chat and text summary | Delivered locally, no Ollama service |
| Coarse monocular layout | Delivered as `scene_3d`, not true reconstruction |
| Docker Compose scale-out | Delivered with gateway, replicas, Postgres, Redis |
| Fast-batch CCTV | Delivered with bounded batches and WebSocket frames |
| 1:1 consented identity demo | Delivered separately from case evidence |

### 15.2 Remaining future work

| Future work | Prerequisite |
|---|---|
| True continuous video tracking | RTSP ingest, tracking, and backpressure design |
| Calibrated correlation confidence | Labelled multi-modal dataset and validation study |
| Photogrammetric 3D | Camera calibration, multiple views, SfM, and metrology controls |
| Production storage/backup | Object storage, retention policy, and tested restore drills |
| Kubernetes/autoscaling | Operational team and resource policy |
| Validated forensic models | Independent dataset, legal review, and expert governance |

---

## 16. References and provenance sources

### 16.1 Model and library sources

| Resource | Used for | Note |
|---|---|---|
| `insightface/buffalo_l` (`deepinsight/insightface`) | SCRFD + ArcFace ResNet-50 | Local checkpoints; upstream model terms apply |
| `CodyNeo/glass_fine_tuned_deepfake_detection` | Synthetic-face screening | Selected by local measurement, not general validation |
| `ultralytics/yolov8n` | COCO object detection | CPU inference |
| `Systran/faster-whisper-base` | Transcription | int8 CTranslate2 runtime |
| `Salesforce/blip-image-captioning-base` | Scene captions | BSD-3-Clause, English-only |
| `Qwen/Qwen2.5-0.5B-Instruct` | Chat, text summary, fusion | Apache-2.0, local files only |
| `speechbrain/spkrec-ecapa-voxceleb` | Voice embedding | Apache-2.0, official PyTorch model; ONNX export rejected |
| HIrisPlex-S published effect directions | Genetic screen | Reimplemented heuristic, not published coefficients |

### 16.2 Academic foundations

1. Walsh, S., et al. (2017). Global skin colour prediction from DNA. *Human Genetics*, 136, 847-863.
2. Walsh, S., et al. (2014). Developmental validation of the HIrisPlex system. *Forensic Science International: Genetics*, 13, 42-53.
3. Chaitanya, L., et al. (2018). HIrisPlex-S eye, hair and skin colour prediction. *Forensic Science International: Genetics*, 35, 123-135.
4. Deng, J., et al. (2019). ArcFace: Additive Angular Margin Loss for Deep Face Recognition. *CVPR*.
5. Guo, J., Deng, J., Lattas, A., & Zafeiriou, S. (2021). Sample and Computation Redistribution for Efficient Face Detection. *arXiv:2105.04714*.
6. Farid, H. (2009). Image Forgery Detection. *IEEE Signal Processing Magazine*, 26(2), 16-25.
7. Jocher, G., et al. (2023). Ultralytics YOLOv8.
8. Radford, A., et al. (2023). Robust Speech Recognition via Large-Scale Weak Supervision. *ICML*.

Unverified citations from the original v1 document were removed. A fabricated
reference is worse than a missing feature.

---

## Appendix A - Module output keys

| Module | Important keys in `outputs` |
|---|---|
| `image_verify` | `faces`, `max_fake_score`, `ela_mean`, `ela_p95`, `exif` |
| `face_match` | `cosine`, `thresholds`, `faces.a`, `faces.b` |
| `video_scan` | `frames_sampled`, `duration_s`, `classes`, `timeline`, `flagged_frames` |
| `audio_scan` | `language`, `duration_s`, `segments`, `synthetic_suspicion`, `spectral` |
| `genetic_screen` | `eye`, `hair`, `skin`, `missing_loci` |
| `identity_match` | `analyses`, `profile`, `profile_released` |
| `scene_describe` | `captions`, `summary`, `source` |
| `scene_3d` | `objects`, `object_count`, `assumptions`, `frames_sampled` |
| `text_scan` | `summary`, `keywords`, `time_references`, `language_hint` |
| `forensic_timeline` | `events`, `correlations`, `window_s` |
| `evidence_fusion` | `modality_matrix`, `links`, `brief`, `open_questions` |

## Appendix B - Key configuration defaults

```text
demo_mode                 = live
max_upload_bytes          = 25 MiB
video_max_seconds         = 60
video_max_frames          = 12
audio_max_seconds         = 120
text_max_chars            = 20000
cctv_max_frames_per_batch = 4
worker_threads            = 1 (local default; 2 in Compose worker)
queue_max                 = 8
jwt_expiry_hours          = 8
face_match_threshold      = 0.50
face_inconclusive         = 0.35
identity_voice_match      = 0.50
deepfake_threshold        = 0.70
yolo_conf                 = 0.45
weapon_conf               = 0.50
spectral_anomaly_threshold = 0.65
caption_model             = Salesforce/blip-image-captioning-base
chat_model                = Qwen/Qwen2.5-0.5B-Instruct
```

## Appendix C - Regenerating this document

```bat
cd /d "D:\D DRIVE DATA\My Projects\Crime Vision AI"
"backend\.venv\Scripts\python.exe" scripts\build_blueprint_pdf.py
```

The PDF builder renders the cover, produces a two-pass contents page, and merges
the result into `Crime-Vision-AI-Documentation.pdf`.

Run the test suite from `backend/` so its isolated scratch database bootstrap is
applied before any application import:

```bat
cd /d "D:\D DRIVE DATA\My Projects\Crime Vision AI\backend"
".venv\Scripts\python.exe" -m pytest -q
```

---

*This document describes the current Crime Vision AI system, its workflow, and its design boundaries.*

