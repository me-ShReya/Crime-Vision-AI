# Crime Vision AI- Multimodal forensic analysis platform

| | |
|---|---|
| **Project** | Crime Vision AI |
| **Document** | Project documentation and implementation guide |
| **Scope** | Architecture, workflows, modules, interface, and deployment notes |
| **Status** | Working implementation with local CPU inference and case-level custody controls |

Crime Vision AI is a self-hosted, CPU-only multimodal forensic decision-support platform built to help investigators review digital evidence in one place. It brings images, videos, audio, text notes, and genetic marker profiles into a single case workspace with hash-based custody checks, modular analysis pipelines, and clear, reviewable outputs.

---

## 1. Project Description

**Crime Vision AI** is a self-hosted, CPU-only multimodal forensic decision-support platform designed to help investigators, forensic examiners, and reviewers inspect digital evidence within a single, auditable chain-of-custody workspace. In everyday investigative work, analysts routinely juggle disconnected utilities: one tool to extract video frames, another to inspect image compression artifacts or EXIF headers, a separate speech-to-text script for audio recordings, and ad-hoc text documents for notes and timelines. That fragmentation weakens traceability and makes it difficult to verify whether an exported finding still corresponds to the original, untouched evidence file. Meanwhile, sending sensitive case material to cloud-hosted AI services introduces privacy, residency, and chain-of-custody risks, while general-purpose chatbots often present guesses without citing where a claim originated.

Crime Vision AI resolves these challenges by uniting five evidence modalities-**images, surveillance video, audio recordings, tabular genetic marker profiles, and pasted investigative text**-behind a strict **hash-first custody model** and **twelve modular analysis pipelines**. Every uploaded file or pasted note is hashed with SHA-256 before any parser touches its bytes, stored read-only inside an isolated vault (`originals/`), and logged in an append-only database audit trail protected by database-level triggers. Derived artifacts such as Error Level Analysis (ELA) heatmaps, face crops, audio spectrograms, annotated video keyframes, and coarse 3D scene layouts are written to a separate `artifacts/` directory so that originals are never overwritten.

Rather than relying on an opaque, monolithic model that declares guilt or identity, Crime Vision AI orchestrates small, specialized offline checkpoints-including **InsightFace SCRFD + ArcFace ResNet-50**, a locally benchmarked **ViT synthetic-image classifier**, **YOLOv8n** (paired with a gated research-only weapon checkpoint), **faster-whisper**, **SpeechBrain ECAPA-TDNN**, **Salesforce BLIP**, and **Qwen2.5-0.5B-Instruct**-behind a standardized `ModuleResult` contract. Every output surfaces its prediction label, calibrated or explicitly `null` confidence score, model provenance tag, runtime telemetry, warnings, and domain limitations. Human examiners retain final authority by marking each lead as `VERIFIED_LEAD` or `DISMISSED`, and can export a hash-stamped PDF dossier summarizing the complete evidentiary record.

---

## 2. Scenarios

Crime Vision AI is engineered around practical investigative and operational scenarios where offline privacy, repeatability, and human-in-the-loop governance matter:

1. **Suspected Synthetic Media & Tampering Triage (Image Forensics)**  
   An investigator receives a portrait or surveillance still circulating online (`CR-2026-0141`, *ATM vestibule incident*) and needs to assess whether it shows indicators of AI generation or post-capture editing. The analyst uploads the image to the case vault, where it is immediately SHA-256 hashed. Running `image_verify` extracts EXIF camera/software tags, generates a JPEG Error Level Analysis (ELA) overlay for interactive before/after inspection, crops detected faces via SCRFD, and scores them with the local synthetic-image classifier (`SYNTHETIC_SUSPECTED`, `INCONCLUSIVE`, or `NO_SYNTHETIC_INDICATOR`).

2. **One-to-One Facial Comparison & Opt-In Identity Verification**  
   When an examiner has two facial photographs from an incident (`atm_suspect_01.jpg` and `reference_portrait.jpg`), the `face_match` module computes L2-normalized 512-dimensional ArcFace embeddings and reports cosine similarity against locally calibrated thresholds (`>= 0.50` match, `0.35-0.50` inconclusive) alongside a side-by-side face crop comparison-explicitly framing similarity as a lead rather than legal proof. Separately, under opt-in consent (`backend/identity/`), `identity_match` compares uploaded image, video, or audio media 1:1 against a single enrolled reference profile and releases self-declared profile details only when every applicable face and voice channel passes verification.

3. **Surveillance Video & Fast-Batch CCTV Screening**  
   Reviewing long or multi-camera CCTV exports manually is slow. Using `video_scan`, the system samples up to 12 frames within the first 60 seconds, runs COCO YOLOv8n alongside the gated 9-class research weapon detector (`weapons_v1`), flags frames containing objects of interest, and produces annotated keyframes. For rapid triage of exported camera frames without filling the immutable vault with raw video streams, examiners use `POST /api/cctv/frames`, `POST /api/cctv/batches`, or the authenticated WebSocket `/api/ws/cctv/{case_id}`, which analyzes frames transiently in memory and persists only derived detection JSON events and frame SHA-256 hashes.

4. **Coarse 3D Spatial Orientation from Monocular Footage**  
   To orient reviewers on where detected individuals or objects appeared relative to a camera, `scene_3d` projects sampled YOLO detections onto a ground plane using an assumed camera height (1.6 m) and 60 deg horizontal field of view. The React Three Fiber 3D viewport renders these markers on a tactical grid with camera frustum lines, pulsing alert beacons on flagged weapons, trajectory sightlines, and preset viewpoints (*Top-Down Tactical*, *Eye-Level Witness*, *Weapon Focus*).

5. **Intercepted Audio Transcription & Spectral Anomaly Screening**  
   In cases involving recorded calls or voice notes (`CR-2026-0142`, *Intercepted call*), `audio_scan` transcribes speech offline using `faster-whisper` (`base`, int8) with optional language selection or English translation, renders a waveform and spectrogram plot, and evaluates a 48 kHz spectral heuristic for high-frequency energy, flatness, and band-energy discontinuity anomalies.

6. **Cross-Modal Case Correlation, Grounded AI Q&A & Court-Ready Dossier Export**  
   When a case spans multiple modalities-video frames, audio transcripts, pasted witness logs (`text_scan`), and synthetic DNA pigmentation screens (`genetic_screen` in `CR-2026-0143`)-`forensic_timeline` sequences completed results with 5-second proximity links, `evidence_fusion` builds a cross-modal brief, and the local **Qwen2.5-0.5B-Instruct** copilot answers examiner follow-up questions strictly grounded in stored case results. Finally, the examiner compiles a hash-stamped ReportLab PDF dossier for formal review.

---

## 3. Technical Architecture

Crime Vision AI follows a **decoupled, layered architecture** that supports both single-machine local operation (SQLite WAL + in-process worker threads) and multi-replica distributed deployment (Docker Compose with Nginx, stateless API and stream services, Redis Streams, PostgreSQL 16, and dedicated CPU worker containers).

### 3.1 System & Deployment Topology

```mermaid
flowchart TD
    Browser["Browser Client (React 18, TypeScript, Vite, Tailwind, Three.js, Framer Motion)"]
    Gateway["Nginx Gateway (:8000) - Single Host Port & WebSocket Upgrade"]
    API["Stateless API Replicas (FastAPI + Uvicorn) - Auth, Custody, Jobs, Chat, Reports"]
    Stream["Stateless Stream Replicas (FastAPI + Uvicorn) - /api/cctv/* & /api/ws/cctv/*"]
    Postgres[("PostgreSQL 16 / SQLite WAL - Cases, Evidence, Jobs, Results, Audit Triggers")]
    Redis[("Redis 7 Streams - Fast Job Dispatch Notifications")]
    Worker["CPU Worker Replicas - 12 Lazy Specialist Pipelines + Per-Module Locks"]
    Vault[("Shared Evidence Vault - Read-Only originals/ + Separate artifacts/")]
    Weights[("Local Model Weights Cache - InsightFace, YOLO, Whisper, ViT, BLIP, Qwen, ECAPA")]

    Browser -->|"HTTP / Multipart / WebSocket + JWT"| Gateway
    Gateway -->|"/api/ws/cctv & /api/cctv"| Stream
    Gateway -->|"All Other Routes & SPA"| API
    API -->|"Custody Writes & Job Enqueue"| Postgres
    API -->|"XADD Notification"| Redis
    Stream -->|"Transient Detection Audit"| Postgres
    Redis -->|"XREADGROUP Wakeup"| Worker
    Postgres <-->|"Atomic Claim (FOR UPDATE SKIP LOCKED)"| Worker
    Worker -->|"Read Originals / Write Artifacts"| Vault
    Worker -->|"local_files_only=True"| Weights
    API -->|"Read Vault / Local Qwen Chat"| Vault
    API -->|"Local Qwen Weights"| Weights
```

*Figure 1 - Layered system and distributed deployment topology of Crime Vision AI.*

### 3.2 Core Architectural Layers & Responsibilities

| Layer | Technologies | Key Responsibilities |
|---|---|---|
| **Presentation Layer** | React 18, TypeScript, Vite, Tailwind CSS, Three.js / React Three Fiber, `@react-three/drei`, Framer Motion, Lucide Icons, `jsPDF` | Dark-mode Forensic Command Center, collapsible case dossier sidebar, interactive 3D ambient scanner, 3D crime scene viewport, ELA comparison slider, audio waveform monitor, examiner review controls, and grounded AI copilot drawer. |
| **Reverse Proxy / Edge** | Nginx 1.27 Alpine (`deploy/nginx.conf`) | Exposes a single host port (`8000`), resolves Docker DNS dynamically, proxies WebSocket upgrades and `/api/cctv/` to `stream` replicas, and routes all other API and SPA traffic to `api` replicas. |
| **API & Streaming Layer** | FastAPI, Uvicorn, Pydantic v2, PyJWT, bcrypt | Issues 8-hour JWT Bearer tokens (`ADMIN`, `EXAMINER`), enforces MIME content sniffing and SHA-256 deduplication, queues durable jobs, serves authenticated file/artifact streams, runs local grounded Qwen chat, and compiles ReportLab PDFs. |
| **Persistence & Custody** | SQLAlchemy 2.x, SQLite WAL (local) / PostgreSQL 16 (distributed) | Stores `users`, `cases`, `evidence`, `analysis_jobs`, `analysis_results`, and `audit_logs`. Database triggers prevent `UPDATE` or `DELETE` on `audit_logs` and protect immutable evidence records. |
| **Dispatch & Worker Pool** | Redis 7 Streams (`noeviction`), `worker.py`, `worker_service.py` | Decouples slow CPU inference from HTTP request handlers. Workers claim jobs atomically via `FOR UPDATE SKIP LOCKED`, enforce per-module thread locks, and recover stale `RUNNING` jobs on startup. |
| **Specialist AI & Signal Stack** | PyTorch (CPU), ONNX Runtime (CPU), InsightFace (`buffalo_l`), Ultralytics YOLOv8n, faster-whisper, SpeechBrain, Transformers (BLIP & Qwen2.5), OpenCV, Pillow, ReportLab | Executes all 12 analysis pipelines locally with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`, guaranteeing zero external cloud calls at runtime. |

### 3.3 Data Model & Custody Flow

```mermaid
erDiagram
    USERS ||--o{ CASES : "leads"
    USERS ||--o{ AUDIT_LOGS : "performs"
    CASES ||--o{ EVIDENCE : "contains"
    CASES ||--o{ ANALYSIS_JOBS : "schedules"
    CASES ||--o{ ANALYSIS_RESULTS : "collects"
    EVIDENCE ||--o{ ANALYSIS_JOBS : "analyzed_by"
    ANALYSIS_JOBS ||--o| ANALYSIS_RESULTS : "produces"
    CASES ||--o{ AUDIT_LOGS : "records"

    USERS {
        int id PK
        string name
        string email
        string role
    }
    CASES {
        int id PK
        string case_number
        string title
        string status
        string created_at
    }
    EVIDENCE {
        int id PK
        int case_id FK
        string modality
        string sha256_hash
        string stored_path
        int file_size
    }
    ANALYSIS_JOBS {
        int id PK
        int evidence_id FK
        string module_name
        string status
        string queued_at
    }
    ANALYSIS_RESULTS {
        int id PK
        int job_id FK
        string prediction_label
        float confidence
        string review_status
        text metrics_json
    }
    AUDIT_LOGS {
        int id PK
        int case_id FK
        string action
        string timestamp
    }
```

*Figure 2 - Entity-relationship schema enforcing chain of custody, durable job execution, and immutable audit logging.*

---

## 4. Prerequisites

To build, verify, and run Crime Vision AI smoothly-either natively on Windows or via Docker Compose-the following software, hardware, and local model assets are required:

### 4.1 Hardware & Operating System
- **Processor:** Multi-core x86_64 CPU (all inference runs strictly on CPU; no GPU or CUDA device is required or assumed).
- **Memory:** Minimum 8 GB system RAM recommended for running full Docker Compose stack alongside browser sessions (chat weights use `bfloat16` with `low_cpu_mem_usage=True` to fit within 8 GB hosts).
- **Storage:** Approximately 6-10 GB free disk space for Python virtual environments, Docker images, local Hugging Face / ONNX / Whisper checkpoints in `backend/weights/`, and the evidence vault.
- **Operating System:** Windows 10/11 (native setup or Docker Desktop with WSL2) or Linux with Docker Engine.

### 4.2 Software & Runtime Tools
- **Python 3.11** (specifically 3.11.9 for native Windows in `backend/.venv`, as prebuilt `onnxruntime` and ML wheels target Python 3.11 rather than newer stubs).
- **Node.js (v20+ / portable v26.13.1) & npm:** Required only for building or developing the React + Vite frontend.
- **Docker Engine 24+ & Docker Compose v2:** Required for containerized multi-replica deployment (`gateway`, `api`, `stream`, `worker`, `postgres`, `redis`, `init`, `seed`).
- **System Libraries (handled automatically in `Dockerfile`):** `ffmpeg`, `libgomp1`, `libglib2.0-0`, and `curl`.

### 4.3 Local Model Checkpoints & Configuration
- **One-Time Weight Provisioning:** Before offline runtime, run `backend/scripts/validate_models.py` and `backend/scripts/download_speaker_checkpoint.py` (with network access once) to populate `backend/weights/`:
  - `models/buffalo_l/` (InsightFace SCRFD + ArcFace `w600k_r50.onnx`)
  - `yolov8n.pt` (Ultralytics COCO object detector) and optional gated `finetuned/weapons_v1/weights/best.pt`
  - `whisper/` (`Systran/faster-whisper-base`)
  - `hf/` (`CodyNeo/glass_fine_tuned_deepfake_detection`, `Salesforce/blip-image-captioning-base`, `Qwen/Qwen2.5-0.5B-Instruct`)
  - `speaker/speechbrain_ecapa/` (`speechbrain/spkrec-ecapa-voxceleb`)
- **Environment File:** Copy `.env.example` to `.env` and configure `CV_POSTGRES_PASSWORD`, `CV_JWT_SECRET` (at least 32 bytes for production/distributed setups), `CV_API_PORT` (default `8000`), and `CV_WORKER_THREADS` (default `2` in Compose).

---

## 5. The Project Workflow

The end-to-end engineering and investigative lifecycle of Crime Vision AI is structured across five cohesive milestones. Together, they move the platform from baseline model validation to secure evidence custody, specialist AI pipelines, interactive 3D visualization, and scalable deployment.

```mermaid
flowchart LR
    M1["Milestone 1: Environment Setup & Model validation Verification Gate"]
    M2["Milestone 2: Core Backend, Custody & Auth Layer"]
    M3["Milestone 3: Specialist AI & Intelligence Pipelines"]
    M4["Milestone 4: Forensic Command Center & 3D UI"]
    M5["Milestone 5: Distributed Scaling & Verification"]

    M1 --> M2 --> M3 --> M4 --> M5
```

*Figure 3 - Five-milestone engineering workflow from Model validation calibration to distributed deployment.*

1. **Milestone 1:** Environment provisioning, CPU-only dependency locking, offline checkpoint caching, deepfake classifier selection, and baseline latency/polarity validation via the Model validation gate.
2. **Milestone 2:** Database schema and immutability triggers, JWT authentication and role-based access control, hash-first evidence ingestion, MIME sniffing, and vault isolation.
3. **Milestone 3:** Lazy pipeline registry, twelve modular analysis pipelines, grounded case chat, fast-batch CCTV ingestion, and hash-stamped ReportLab PDF dossier generation.
4. **Milestone 4:** Dark-mode React + TypeScript Forensic Command Center, collapsible case history sidebar, Three.js 3D neural scanner and crime scene reconstruction, audio/ELA inspection, and client/server PDF export.
5. **Milestone 5:** Multi-replica Docker Compose architecture with Nginx gateway, PostgreSQL `SKIP LOCKED` job claiming, Redis Streams dispatch, runtime memory/offline hardening, and full test suite verification.

---

## 6. Milestone 1 - Environment Provisioning, Model Selection & Model validation Verification Gate

Milestone 1 establishes a reproducible, strictly CPU-only software foundation and proves-through empirical measurement on the target hardware-that every local AI checkpoint loads offline and behaves with the expected label polarity before application code depends on it.

### Key Activities Included in Milestone 1
1. **Virtual Environment & CPU Dependency Installation:**  
   Configure Python 3.11 inside `backend/.venv` (to match available CPU wheels for packages such as ONNX Runtime) using `scripts/setup_python311_env.ps1` and `backend/requirements.txt`. Install CPU-only PyTorch, TorchVision, and TorchAudio wheels (`providers=["CPUExecutionProvider"]` for ONNX Runtime), OpenCV, Pillow, NumPy (`>=2.0,<2.8`), InsightFace, Ultralytics, faster-whisper, Transformers, SpeechBrain, ReportLab, Matplotlib, `pytest`, and `httpx`. For frontend tooling, verify Node.js and `esbuild` script execution permissions.
2. **Synthetic & Non-Identifying Fixture Preparation (`backend/scripts/make_fixtures.py`):**  
   Provision safe demonstration fixtures under `backend/fixtures/` (`media/`, `dna/`, `text/`) containing zero real investigative subjects: visually verified StyleGAN portraits (`gan_face.jpg`, `gan_face_variant.jpg`, `gan_face_b.jpg`), vehicle/scene images (`carpark_a.jpg`), synthetic surveillance clips (`lobby.mp4`), SAPI-synthesized speech (`interview.wav`), fabricated 41-marker DNA CSVs (`profile_light.csv`), and synthetic text notes (`synthetic_note.txt`).
3. **Deepfake Classifier Benchmarking (`eval_deepfake_models.py` & `pick_deepfake_model.py`):**  
   Evaluate six candidate Hugging Face deepfake checkpoints against local fixtures (`backend/weights/deepfake_eval.json` and `deepfake_selection.json`). Reject models that invert labels or misclassify authentic vs. synthetic images, and select `CodyNeo/glass_fine_tuned_deepfake_detection` (4/4 accuracy on fixtures, 334 ms median CPU latency) with an explicit inconclusive band (`0.50-0.70`) and suspected threshold (`>= 0.70`).
4. **One-Time Checkpoint Provisioning & Model Validation Gate (`validate_models.py` & `download_speaker_checkpoint.py`):**  
   Download and cache all required models locally under `backend/weights/` so runtime operates completely offline. Execute `validate_models.py` across all 8 sections (`failures: none`) to measure cold load and inference latencies into `backend/weights/model_validation.json` (e.g., SCRFD detect `792 ms`, YOLOv8n `975 ms`, Whisper `base` int8 `4.12 s` on 17.7 s speech, BLIP cold caption `13.2 s`, Qwen cold answer `10.2 s`).
5. **Opt-In Identity Calibration & Research Weapon Gate (`enroll_identity.py`, `calibrate_identity.py`, `train_weapon_detector.py`):**  
   Optionally enroll a single consenting participant into `backend/identity/enrolled/` (validating face 0.754-0.809 vs. synthetic unrelated 0.025-0.002, and voice 0.622-0.739 vs. unrelated 0.026-0.146 in `CALIBRATION.md`), and validate the CPU-trained 9-class research weapon detector (`archive (2).zip` + `archive (3).zip`, repaired labels, deduplicated 621 images) against a 0.40 mAP50 gate (achieving 0.6583 at 416 px and 0.7097 at 512 px + TTA).
6. **End-to-End Smoke Test (`backend/scripts/smoke_test.py`):**  
   Execute real CPU inference across all pipelines on synthetic fixtures in a temporary directory and verify that a valid hash-stamped ReportLab PDF dossier is generated without mocking.

---

## 7. Milestone 2 - Core Backend Custody, Database Schema & Authentication Layer

Milestone 2 builds the FastAPI application backbone, authentication boundary, and immutable evidence vault that enforce forensic integrity across every request.

### Key Activities Included in Milestone 2
1. **Application Factory & Typed Configuration (`app/main.py`, `app/config.py`):**  
   Initialize the FastAPI server with lifespan management (database initialization, interrupted job sweep, optional in-process worker startup), CORS rules for local dev ports, static SPA fallback serving (`_SPAStaticFiles`) when `frontend/dist/` is present, and centralized Pydantic `Settings` (`CV_*` environment variables covering upload caps, module limits, thresholds, and model identifiers).
2. **Authentication & Role-Based Access Control (`app/security.py`, `app/deps.py`, `app/routers/auth.py`):**  
   Implement `bcrypt` password hashing and 8-hour HS256 JWT Bearer tokens (`POST /api/auth/login`, `GET /api/auth/me`) supporting two explicit roles: `EXAMINER` and `ADMIN`. Protect every investigative, upload, analysis, chat, and report route behind dependency-injected token verification.
3. **Database Schema & Immutability Triggers (`app/db.py`, `app/models.py`, `app/schemas.py`):**  
   Define SQLAlchemy models for `users`, `cases`, `evidence`, `analysis_jobs`, `analysis_results`, and `audit_logs`, mirrored by strict Pydantic request/response schemas. Install database-level triggers in both SQLite (WAL mode) and PostgreSQL that abort any `UPDATE` or `DELETE` against `audit_logs` and safeguard custody rows, plus a partial unique index (`uq_jobs_active`) preventing duplicate concurrent jobs on the same evidence/module pair.
4. **Hash-First Evidence Ingestion & Vault Isolation (`app/storage.py`, `app/routers/evidence.py`, `app/audit.py`):**  
   Stream uploads to temporary files, compute SHA-256 hashes *before* decoding media, reject duplicate hashes within the same case (`HTTP 409`), and validate true file types using magic-byte sniffing (`_detect_mime` / `resolve_mime`) against an explicit allowlist rather than trusting client filenames. Write originals read-only into `evidence_vault/originals/<prefix>/<sha256>.<ext>`, support immutable pasted-text `DOC` ingestion (`POST /api/cases/{id}/text`), extract best-effort EXIF GPS/timestamps, expose on-demand re-hashing (`GET /api/evidence/{id}/verify`), and record `audit_logs` entries for every action.

```mermaid
sequenceDiagram
    participant Client as Browser (JWT)
    participant API as FastAPI Evidence Router
    participant Sniffer as Magic-Byte & SHA-256 Engine
    participant Vault as Read-Only Vault (originals/)
    participant DB as SQLite / Postgres (audit_logs)

    Client->>API: POST /api/cases/{id}/evidence (file)
    API->>Sniffer: Stream to temp file & compute SHA-256
    Sniffer->>Sniffer: Sniff magic bytes against MIME allowlist
    Sniffer->>DB: Check duplicate (case_id, sha256_hash)
    API->>Vault: Store read-only at originals/{prefix}/{hash}.{ext}
    API->>DB: Insert Evidence row + append-only audit row
    API-->>Client: 201 EvidenceOut (id, modality, sha256_hash)
```

*Figure 4 - Hash-first evidence ingestion and immutable vault storage sequence.*

---

## 8. Milestone 3 - Specialist AI Pipelines, Grounded Intelligence & Dossier Generation

Milestone 3 implements the twelve modular analysis modules, cross-modal intelligence endpoints, and automated PDF reporting behind a single deterministic envelope.

### Key Activities Included in Milestone 3
1. **Lazy Pipeline Registry & Unified Envelope (`app/pipelines/registry.py`, `app/pipelines/base.py`, `app/pipelines/context.py`):**  
   Register all twelve modules with deferred imports so web processes avoid loading PyTorch, ONNX Runtime, or Whisper until needed. Standardize every module return value as a `ModuleResult` carrying `label`, `confidence` (or `null` when uncalibrated), `outputs`, `model_name`, `provenance`, `runtime`, `limitations`, `warnings`, and registered derived artifacts.
2. **Core Five Screening Modules:**  
   - `image_verify`: Extracts EXIF metadata, builds a magnified JPEG Error Level Analysis (`ela_overlay.png`), detects up to 3 faces with SCRFD, saves face crops, and runs the deepfake classifier.
   - `face_match`: Runs 1:1 cosine similarity between two uploaded images using ArcFace R50 embeddings and writes a side-by-side face crop artifact.
   - `video_scan`: Samples up to 12 frames inside 60 seconds, executes COCO YOLOv8n plus the gated `weapons_v1` detector (only active when `metrics.json` confirms `gate.passed: true`), builds a frame timeline, flags objects of interest, and saves annotated keyframes.
   - `audio_scan`: Transcribes up to 120 seconds via `faster-whisper` (`base`, int8) with language/translation parameters, computes 48 kHz spectral features (HF energy ratio, flatness, band discontinuity) for heuristic synthetic suspicion scoring, and renders `signal_plots.png` (waveform + spectrogram).
   - `genetic_screen`: Parses 41 rsIDs from CSV profiles using an additive effect-direction heuristic and emits eye, hair, and skin pigmentation probability distributions.
3. **Extended Vision, Language, Biometric & Correlation Modules:**  
   - `identity_match`: Opt-in 1:1 verification comparing uploaded image/video/audio against one consented enrollment (`backend/identity/enrolled/`) via ArcFace + SpeechBrain ECAPA-TDNN, releasing the demo profile only when all applicable channels verify.
   - `scene_describe`: Generates local English BLIP image captions (Salesforce/blip-image-captioning-base, local) for images or 8 sampled video frames (`scene_describe.json`, `scene_describe.md`).
   - `scene_3d`: Projects sampled YOLO bounding boxes onto an assumed ground plane (1.6 m camera, 60 deg FOV) to output cluster coordinates (`scene_layout.json`) and a top-down diagram (`scene_layout.svg`).
   - `text_scan`: Extracts timestamps, emails, phones, script hints, and keywords deterministically, paired with a neutral Qwen2.5 summary.
   - `forensic_timeline` & `evidence_fusion`: Indexes completed case results, identifies 5-second temporal proximity links (`confidence: null`), builds a complementary-modality matrix, and generates a cited Qwen2.5 brief.
4. **Grounded Case Chat, Fast-Batch CCTV & ReportLab Dossiers (`app/routers/intelligence.py`, `app/routers/reports.py`, `app/pipelines/report_pdf.py`):**  
   Expose `POST /api/cases/{id}/chat` (grounding Qwen2.5 strictly in a digest of stored case results), `GET /api/cases/{id}/timeline`, transient CCTV frame/batch endpoints (`/api/cctv/frames`, `/api/cctv/batches`, `WS /api/ws/cctv/{id}`), and `POST /api/cases/{id}/report` generating hash-stamped ReportLab A4 PDF dossiers containing evidence hashes, findings, thumbnail artifacts, limitations, and audit history.

```mermaid
flowchart TD
    Ingest["Evidence Ingested (IMAGE / VIDEO / AUDIO / DNA / DOC)"]
    Queue["POST /api/analyze -> Durable Job Row (QUEUED)"]
    Dispatch["Worker Claims Job (SKIP LOCKED) + Per-Module Lock"]

    Ingest --> Queue --> Dispatch

    Dispatch --> Core["Core Pipelines: image_verify, face_match, video_scan, audio_scan, genetic_screen"]
    Dispatch --> Ext["Extended Pipelines: identity_match, scene_describe, scene_3d, text_scan"]
    Dispatch --> Corr["Correlation: forensic_timeline, evidence_fusion"]

    Core --> Envelope["Standardized ModuleResult Envelope (Label, Confidence, Provenance, Limitations)"]
    Ext --> Envelope
    Corr --> Envelope

    Envelope --> DB["Persist to analysis_results + Write Vault Artifacts"]
    DB --> Downstream["Case Chat, Examiner Review (VERIFIED_LEAD / DISMISSED), ReportLab PDF Dossier"]
```

*Figure 5 - End-to-end analysis pipeline orchestration and result persistence flow.*

---

## 9. Milestone 4 - Forensic Command Center Frontend & Interactive 3D Visualization

Milestone 4 transforms the user interface (`frontend/src/`) into an interactive dark-mode Forensic Command Center built with React 18, TypeScript, Tailwind CSS, Framer Motion, Three.js / React Three Fiber, and `jsPDF`, while keeping every backend API contract intact.

### Key Activities Included in Milestone 4
1. **Design System, Typography & Typed API Client (`index.html`, `tailwind.config.js`, `index.css`, `api/client.ts`, `api/types.ts`):**  
   Establish the obsidian/slate palette (`#090D16`, `#0F172A`, glassmorphic `#1E293B/70` surfaces, cyan `#06B6D4`, emerald `#10B981`, crimson `#EF4444`, amber `#F59E0B`) paired with `Inter` and `JetBrains Mono`. Preserve typed REST wrappers, Bearer token injection, `useAuthedBlob` (object-URL streaming for authenticated images, video, audio, and artifacts), and `useJobPolling` (1 Hz status polling).
2. **Collapsible Case History Sidebar & Quick-Jump Navigation (`SidebarHistory.tsx`, `SectionStepper.tsx`, `utils/caseHistory.ts`):**  
   Build a collapsible Gemini-style left sidebar featuring a **"+ New Forensic Case"** action, modality badges, search filtering, inline **Rename Case** (`PATCH /api/cases/{id}`), and **Delete Case** with a confirmation modal. Add a sticky **SectionStepper** (`Overview  Live Analysis  Suspect Match  3D Crime Scene  Forensic Report`) synchronized with scroll position via `IntersectionObserver`.
3. **3D Hero Overview & Multimodal Analysis Workspace (`HeroOverview3D.tsx`, `EvidenceWorkspace.tsx`, `TiltCard.tsx`):**  
   Render a cursor-reactive Three.js wireframe neural globe and holographic grid behind live backend telemetry (`GET /api/health`, `/api/system/models`, `/api/system/deployment`). Implement a drag-and-drop evidence uploader supporting automatic case initialization, live media previews (image + ELA comparison `OverlaySlider`, video player, animated canvas audio waveform monitor), module checkboxes, 1:1 facial comparison selector, multi-stage scanning laser overlay during active jobs, pasted-text DOC ingestion, and transient CCTV frame checks.
4. **Biometric Verification Panel & Interactive 3D Crime Scene (`SuspectMatchCard.tsx`, `CrimeScene3D.tsx`):**  
   Display side-by-side evidence vs. enrolled profile comparisons with an animated SVG radial similarity gauge for `identity_match` / `face_match` results, alongside clean unidentified-POI messaging when unverified. Automatically reconstruct spatial detections from `scene_3d`, `video_scan` flagged frames, or image bounding boxes inside an interactive Three.js viewport featuring a tactical grid, camera FOV frustum, pulsing crimson weapon beacons, trajectory lines, clickable 3D evidence pins, and animated camera presets.
5. **Forensic Report, Save Prompt & Grounded AI Copilot (`ForensicReport.tsx`, `SaveHistoryPrompt.tsx`, `ForensicChatDrawer.tsx`):**  
   Consolidate executive metadata, deepfake verdicts, suspect status, object inventories, timeline/fusion summaries, detailed `ResultCard` review controls, and `AuditTable` custody logs. Provide one-click hash-stamped server PDF export with automatic `jsPDF` client-side fallback, a post-analysis save-to-history banner, and both inline and floating-drawer Qwen2.5 Forensic Copilot interfaces with per-case thread persistence.

---

## 10. Milestone 5 - Scalable Distributed Deployment, Hardening & Verification

Milestone 5 prepares Crime Vision AI for multi-replica container orchestration, resolves runtime edge cases discovered during deployment, and validates the complete system through automated tests and live checks.

### Key Activities Included in Milestone 5
1. **Multi-Service Docker Compose Stack (`Dockerfile`, `docker-compose.yml`, `deploy/nginx.conf`):**  
   Build a two-stage `Dockerfile` (Node 20 Alpine compiling `frontend/dist`, Python 3.11 Slim hosting the backend and static assets). Orchestrate `gateway` (Nginx), `api` (stateless web API), `stream` (dedicated CCTV REST/WebSocket handler), `worker` (headless inference consumer), `postgres` (PostgreSQL 16 system of record), `redis` (Redis 7 Streams), `init` (one-shot schema bootstrap with advisory locking), and `seed` (`demo` profile).
2. **Atomic Job Claiming & Crash Recovery (`app/worker.py`, `app/worker_service.py`):**  
   Replace process-local queue coupling in distributed mode with PostgreSQL `FOR UPDATE SKIP LOCKED` job claiming, Redis Stream `XREADGROUP` notifications, periodic `QUEUED` sweeps so lost Redis events self-heal, and automatic requeuing (with audit entries) of stale `RUNNING` jobs if a worker restarts mid-inference.
3. **Container & Runtime Hardening (Recorded in `DECISIONS.md`):**  
   - Bind only Nginx to host port `8000` and disable container HTTP healthchecks on the `worker` service so replicas can scale cleanly (`--scale api=2 --scale worker=3 --scale stream=2`).
   - Install `torch`, `torchvision`, and `torchaudio` together from the PyTorch CPU wheel index so `transformers` and `speechbrain` never load CUDA shared libraries (`libcudart.so.13`).
   - Configure `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1`, and `TRANSFORMERS_OFFLINE=1`, and load `Qwen2.5-0.5B-Instruct` in `bfloat16` with `low_cpu_mem_usage=True` so local chat fits comfortably on 8 GB hosts alongside Postgres, Redis, and worker containers.
   - Configure dynamic Docker DNS resolution (`resolver 127.0.0.11`) in Nginx so recreated upstream containers never leave stale IPs.
4. **Full Verification Suite:**  
   Verify backend correctness with `pytest` (`86` fast unit/API/custody/recovery tests), model health via `validate_models.py` (`8/8` sections) and `smoke_test.py` (`13` live module runs + PDF), frontend integrity via `tsc --noEmit && vite build`, and Compose syntax via `docker compose config --quiet`.

---

## 11. Exploring the Web Pages

The Crime Vision AI web application exposes four cohesive routes under React Router (`frontend/src/App.tsx`), wrapped by authentication guards (`RequireAuth`) and a shared application shell (`Layout.tsx`).

### 11.1 Login Page (`/login` - `Login.tsx`)
- **Purpose:** Authenticates `EXAMINER` and `ADMIN` personnel into the offline forensic terminal via `POST /api/auth/login`.
- **Key Elements:** Obsidian tactical-grid backdrop, glassmorphic credential card with email and passphrase inputs, authentication error feedback, decision-support disclaimer banner, and quick reference to seeded demo credentials (`examiner@crimevision.local`).

### 11.2 Command Center Dashboard (`/cases` - `CaseDashboard.tsx`)
- **Purpose:** Serves as the primary landing page after login, rendering the unified Forensic Command Center ready either for immediate live evidence ingestion or for reopening prior cases.
- **Key Elements:**
  - **Collapsible Case Dossiers Sidebar (`SidebarHistory.tsx`):** Lists saved cases with case number, modality badge (`Video`, `Image`, `Audio`, `DNA`, `Doc`), timestamp, evidence/result counts, filter input, **"+ New Forensic Case"** button, and a three-dot menu for inline renaming or removing entries from history.
  - **Recent Saved Investigations Strip:** One-click cards for recently accessed cases.
  - **Live Ingestion Readiness:** Dropping any evidence file directly on `/cases` automatically creates a new backend case, hashes and uploads the file, and transitions seamlessly into `/cases/:caseId`.

### 11.3 Case Investigation Workspace (`/cases/:caseId` - `CaseWorkspace.tsx`)
- **Purpose:** Provides the full five-stage multimodal investigation workflow for an active case, navigated smoothly by vertical scrolling or the sticky **Section Stepper** (`01 Overview` through `05 Forensic Report`).
- **Key Sections on the Page:**
  1. **01  Model Initialization & 3D Overview Banner (`HeroOverview3D.tsx`):** Displays live engine health (`AI ENGINE ONLINE`), loaded pipeline chips, queue/worker telemetry, a cursor-reactive Three.js wireframe scanner globe, capability overview cards, and the **"Start Live Analysis"** CTA.
  2. **02  Live Forensic Analysis Workspace (`EvidenceWorkspace.tsx`):** Houses the drag-and-drop media uploader, **"+ Paste Text / Log"** drawer, **"Transient CCTV Check"** drawer, live preview viewport (supporting image zoom, before/after ELA slider, video playback, and animated audio waveform), module selector with 1:1 `face_match` pair dropdown, multi-stage laser scan overlay during job polling, and the SHA-256 **Evidence Custody Register** with on-demand `Verify` checks.
  3. **03  Suspect & Database Verification Panel (`SuspectMatchCard.tsx`):** Renders either a high-contrast **"SUSPECT MATCH CONFIRMED"** panel (side-by-side uploaded evidence crop vs. enrolled record, animated SVG similarity gauge, profile fields, and disclaimer) or an **"Unidentified Person of Interest"** card, complete with `Verified lead` and `Dismiss` examiner review buttons.
  4. **04  Interactive 3D Crime Scene Reconstruction (`CrimeScene3D.tsx`):** Displays a Three.js tactical floor grid, camera FOV frustum, cyan subject markers, pulsing crimson weapon alert beacons, trajectory sightlines, clickable 3D evidence pins with coordinate readouts, and animated camera presets (*Tactical Orbit*, *Top-Down Tactical View*, *Eye-Level Witness View*, *Weapon Focus*).
  5. **05  Forensic Analysis Report & Export (`ForensicReport.tsx`):** Organizes findings across three sub-tabs (*Executive Report Summary*, *Detailed Module Findings*, and *Chain of Custody Audit*), accompanied by **"Download Forensic PDF Report"** (hash-stamped server dossier with `jsPDF` fallback), **"Quick PDF (jsPDF)"**, and a link to the full dossier preview.
  6. **Save-to-History Banner & Forensic AI Copilot (`SaveHistoryPrompt.tsx`, `ForensicChatDrawer.tsx`):** Allows naming/saving or discarding the investigation from history, while both an inline Q&A panel and a floating slide-out **Forensic Copilot** drawer query `POST /api/cases/{id}/chat` with suggested forensic prompts.

### 11.4 Dossier Preview Page (`/reports/:caseId` - `ReportView.tsx`)
- **Purpose:** Provides a structured pre-export review page so examiners can inspect the exact evidentiary record before stamping a PDF artifact.
- **Key Elements:** Case metadata block, full-width Evidence Custody table displaying complete 64-character SHA-256 hashes and file sizes, itemized Findings list with provenance chips, confidence percentages, review statuses, and explicit model limitations, plus a **"Generate Hash-Stamped PDF"** trigger that saves and downloads the ReportLab artifact (`GET /api/cases/{id}/report/{artifact_id}`) and displays its resulting SHA-256 checksum.

---

## 12. Conclusion

Crime Vision AI demonstrates that an offline, CPU-only forensic workbench can deliver broad multimodal coverage without compromising evidentiary integrity, transparency, or engineering discipline. Rather than masking statistical uncertainty behind black-box confidence scores or outsourcing sensitive investigative media to external cloud APIs, the platform anchors every workflow in three foundational guarantees: **immutable hash-first evidence custody**, **explicit provenance and limitations on every AI lead**, and **mandatory human examiner review**.

Across its five engineering milestones, from initial benchmarking and model validation to twelve modular analysis pipelines, an interactive React and Three.js workspace, and a fault-tolerant Docker Compose deployment, Crime Vision AI provides a structured, reviewable forensic workflow. The system keeps custody controls, provenance, and human review at the center, and it presents model outputs as decision-support leads rather than final forensic conclusions.
