# Decision log — Crime Vision AI

Every choice below was made against a measured constraint on this machine, not
against a vendor claim. The date is 2026-11-29 unless noted; the extended
capability decisions are dated 2026-11-30.

## Environment

| Decision | Reason |
|---|---|
| Python 3.11 in `backend/.venv` | The system `python` is a Microsoft Store stub; 3.15 has no `onnxruntime` wheel. 3.11.9 has prebuilt wheels for every dependency. |
| CPU only, `providers=["CPUExecutionProvider"]` | Requirement. `torch.cuda.is_available()` is false; no GPU claim appears in code or docs. |
| `numpy>=2.0,<2.8`, `opencv-python` (not headless) | Required by OpenCV 5.x / SciPy 1.18; installed and import-verified. The blueprint's old `numpy<2` / `-headless` pins were obsolete. |
| Portable Node 26.13.1 in `C:\Users\USER\AppData\Local\nodejs-portable` | No admin rights. Use `npm.cmd`, not `npm.ps1` (PowerShell execution policy). |
| `npm install-scripts approve esbuild` + `npm rebuild esbuild` | npm 11 blocks postinstall scripts; Vite could not start until esbuild's binary was approved. |

## Models

| Module | Choice | Evidence |
|---|---|---|
| Face detection + embedding | InsightFace `buffalo_l`: SCRFD detector + ArcFace ResNet-50 (`w600k_r50`), 512-D | Detects the synthetic fixture (`det_score` 0.752). Same-image cosine 0.986, different-image cosine 0.077. |
| Synthetic-image classifier | `CodyNeo/glass_fine_tuned_deepfake_detection` | Selected by `backend/scripts/pick_deepfake_model.py`: 4/4 correct, 334 ms median. Both StyleGAN portraits flagged (0.951 / 0.974); cat and car-park photos not (0.359 / 0.467). |
| Rejected classifiers | `dima806/deepfake_vs_real_image_detection`, `Wvolf/ViT_Deepfake_Detection`, `prithivMLmods/open-deepfake-detection`, `prithivMLmods/Deep-Fake-Detector-v2-Model`, `Ateeqq/ai-vs-human-image-detector` | Mislabelled real photographs or the StyleGAN portraits; see `backend/weights/deepfake_eval.json` and `deepfake_selection.json`. |
| Thresholds | synthetic ≥ 0.70, inconclusive 0.50; face match ≥ 0.50, inconclusive 0.35 | Synthetic scores 0.951/0.974 vs real 0.359/0.467. The 0.50–0.70 band is reported as inconclusive instead of being forced to a verdict. |
| Object detection | YOLOv8n via ultralytics, CPU | Loads in 633 ms; 975 ms per 640px frame; 8 detections on the fixture. Only `scissors` and `baseball bat` are flagged — COCO has no `knife` or firearm class. |
| Transcription | faster-whisper `base` int8 | 17.7 s of speech transcribed in 4.12 s, language `en` (p=0.999). Transcription only; the synthetic-audio score is a labelled spectral heuristic. |
| Pigmentation screen | Additive effect-direction heuristic, `provenance=heuristic:hirisplex-effect-directions` | Not the published HIrisPlex-S coefficients. 41 markers parsed; `allele_count` is explicitly the count of the *light-associated* allele. |

## Measured latency (Day 0 gate)

Source: `backend/weights/model_validation.json`, Python 3.11.9 / AMD64 / Intel
i7-8650U-class CPU. Cold start is paid once per process.

| Operation | Measured |
|---|---:|
| SCRFD + ArcFace load | 5,608 ms |
| SCRFD detect (1024²) | 792 ms |
| Classifier processor load | 4,462 ms |
| Classifier model load | 1,982 ms |
| Classifier inference | 334 ms median |
| YOLOv8n load | 633 ms |
| YOLOv8n inference | 975 ms |
| faster-whisper load | 3,930 ms |
| Whisper transcription (17.7 s) | 4,120 ms |
| 41-marker CSV parse + score | < 20 ms |

End-to-end smoke test (`backend/scripts/smoke_test.py`, cold process, real
inference over all five fixtures plus a PDF):

| Module | Wall time | Result |
|---|---:|---|
| `image_verify` | 44.3 s | `SYNTHETIC_SUSPECTED` |
| `face_match` | 1.39 s | `MATCH` |
| `video_scan` | 3.65 s | `OBJECTS_DETECTED` |
| `audio_scan` | 17.1 s | `TRANSCRIBED` |
| `genetic_screen` | 0.75 s | `BLUE_EYES / BLOND_HAIR / VERY_PALE_SKIN` |
| `report_pdf` | — | 11,480-byte hash-stamped PDF |

The first `image_verify` call is slow because the classifier processor and
weights are loaded on demand. Timings are stored on every result row in
`analysis_results.metrics_json`.

## Fixtures and honesty constraints

- Both face fixtures are visually verified StyleGAN portraits from Wikimedia
  Commons (`Woman_1.jpg`, `GAN_deepfake_white_girl.jpg`). Files titled `Man 2.jpg`,
  `Boy 1.jpg` and `This Person Does Not Exist example.jpg` were rejected as real
  photographs despite their Commons GAN categories.
- All other media contains no human faces: cats, two car parks, a synthetic
  car-park video and SAPI-generated speech. DNA is fabricated.
- Wikimedia requires the descriptive UA `CrimeVisionAI-fixtures/0.1`; browser
  UAs get 403, and disallowed thumbnail sizes get 400.
- Every model result carries `limitations`; every UI view marks output as
  decision support. Reports are **hash-stamped**, not digitally signed.
- PDF uses ReportLab. Charts use Matplotlib. No cloud service is contacted at
  runtime.

## Scope cuts

Dropped from the three-day MVP: Docker, Leaflet map, BLIP captioning, Three.js,
Groq, admin-approval workflow, PUBLIC role, GFP-GAN / Real-ESRGAN, FAISS 1:N
search, model training, and a replay/demo mode. All demo results are computed
live. BLIP captioning and local chat were reinstated on 2026-11-30 after the
user chose small local checkpoints; see the extended-capability section below.
Groq was never reinstated: it is a cloud service and would break offline
operation.

After the MVP, a request was made to add ~1,000 training inputs per module. I
added an **offline dataset drop zone and validator** (`backend/datasets/`,
`backend/scripts/prepare_datasets.py`) but have not wired any trainer into the
application. Training will change provenance, thresholds and limitations, and
each candidate must beat the current checkpoint on the same held-out fixtures
before being selected. No case evidence is used as training input by default.

Because the user's dataset ZIPs are randomly named, I added
`backend/scripts/inspect_dataset_zips.py`: it reads ZIP metadata only, refuses
path-traversal entries, and proposes the module for each archive. Its mapping
must be confirmed before extraction or training; it is not treated as
authoritative.

## Weapon detector training (post-MVP, research-only)

The supplied archives were inspected without extraction and mapped to the video
module. `archive (2).zip` (714 weapon images + labels) and `archive (3).zip`
(146 knife VLM entries) were used; `archive.zip` (byte-identical duplicate of `archive (3).zip`),
`archive (1).zip` (fight videos, no boxes) and `YouTube-GDD-main.zip` were
not. Class IDs in `archive (2)` were corrupted (888/1,155 boxes all class 0) and
were repaired from filename prefixes. 426 byte-identical duplicates were removed
to prevent leakage, leaving 621 images with 1,275 boxes plus 120 converted knife
boxes. Splits: train 486 / val 71 / test 64. SCRFD found faces in 5/60 sampled
training images, so licence, source URL and consent are all recorded as
**unverified** and `demo_safe: false`.

The CPU YOLOv8n trainer ran 25 epochs (~54 min, Intel i7-8550U). Held-out test:
mAP50 **0.6583**, mAP50-95 0.502 versus a 0.40 gate — **PASS**. The checkpoint
is only loaded when `metrics.json` records `gate.passed: true`; tests cover a
saved checkpoint with missing/failed gate records being ignored. Detector output
is decision support only: it never assesses intent and is not a validated
forensic classifier. Sword was the weakest class (mAP50 0.361) and should not be
trusted in the demo.

Deployment inference was later tuned with `eval_weapon_detector.py` over the
held-out split. **512 px + TTA** measured mAP50 **0.7097**, mAP50-95 0.5302 at
~132 ms/frame on CPU, versus 0.6583 / 0.502 at the 416 px baseline. The 512
setting is now the default in `config.py`; the gate still evaluates the 416
training baseline, and `metrics.json` records the deployment result separately.
This is a 64-image test split, so the gain is recorded as a measured deployment
choice, not evidence of generalisation.

## Enrolled identity (post-MVP, opt-in)

The user asked to recognise their own face and voice in uploaded media and show
their profile. This is **enrolment plus 1:1 verification**, not training and
not 1:N identification. It reverses two earlier scope decisions under explicit,
revocable consent:

- One consenting subject is enrolled from reference media in
  `backend/identity/incoming/`; case evidence is never used as enrolment input
  and enrolment media is never case evidence.
- Face uses the existing SCRFD + ArcFace R50 embeddings; voice uses the official
  Apache-2.0 `speechbrain/spkrec-ecapa-voxceleb` checkpoint (192-D cosine), run
  on CPU through SpeechBrain/PyTorch with the model's own sentence feature
  normalisation and global embedding mean.
- An ONNX conversion of the same checkpoint
  (`vedk00/ecapa-voxceleb-speaker-embedding-onnx`) was rejected after
  measurement: its embeddings were nearly orthogonal to the official model and
  unrelated speakers scored up to 0.87, which would have produced false accepts.
  SpeechBrain's Python package needed a one-line `torchaudio.list_audio_backends`
  compatibility patch; Resemblyzer was rejected because its VAD dependency needs
  Visual C++ Build Tools, which are deliberately out of scope.
- Demo thresholds: face 0.50 / 0.35, voice 0.50 / 0.35. These are demonstration
  settings, not calibrated forensic thresholds. Leave-one-out on the enrolled
  subject's own references measured face 0.754–0.809 and voice 0.622–0.739;
  unrelated synthetic faces scored −0.025–0.002 and unrelated speech
  0.026–0.146. See `backend/identity/CALIBRATION.md`.
- The profile is **self-declared demo data** and is labelled "NOT an official
  criminal record". It is released only when every applicable channel verifies;
  an inconclusive or conflicting channel releases nothing.
- There is no gallery, no watchlist, no 1:N search, and no real criminal-record
  lookup. See `backend/identity/README.md`.

## Extended capabilities (post-MVP, 2026-11-30)

The user asked for real-time CCTV analysis, advanced evidence correlation,
better 3D construction, broader multilingual support and scalable forensic
deployment. Each request was scoped against measured CPU cost and the honesty
contract before implementation.

| Request | Decision | Evidence / limitation |
|---|---|---|
| Scene description | Local `Salesforce/blip-image-captioning-base` (BSD-3-Clause), loaded directly through `BlipProcessor` / `BlipForConditionalGeneration` | Transformers 5 removed the `image-to-text` pipeline helper, so the processor/model classes are used explicitly. Cold caption 13.2 s; 8 sampled frames ~25 s. English-only; can omit or hallucinate detail. |
| Case chat / text grounding | Local `Qwen/Qwen2.5-0.5B-Instruct` (Apache-2.0, safetensors only), `local_files_only=True`, grounded in a digest of stored case results | Cold answer 10.2 s; 29+ languages. No retrieval beyond the case, no cloud fallback, no identity or guilt claims. |
| Coarse 3D layout | Monocular ground-plane projection from sampled YOLO detections, with an assumed 1.6 m camera and 60° FOV | Deliberately **not** photogrammetry, SfM or metrology. Class heights are coarse averages. Output is a labelled SVG sketch. No depth network was downloaded. |
| Pasted text | Ingest as immutable DOC evidence via `/api/cases/{id}/text`, then deterministic extraction plus a local Qwen summary | Same SHA-256 and audit path as file uploads. Extraction rules are pattern-based and Latin-script-biased; a script hint is reported rather than a language claim. |
| Timeline / fusion | Deterministic indexes of completed results; 5 s proximity window and complementary-modality pairs; Qwen only phrases the brief | Links carry `confidence: null` and are labelled leads. No identity is merged across evidence. |
| Multilingual audio | Expose `language` and `translate` analysis params on `audio_scan` | Whisper auto-detects by default; explicit language/English translation is available. No claim that every downstream module is multilingual. |
| Real-time CCTV | Token-authenticated `/api/ws/cctv/{case_id}` frames plus REST `/api/cctv/frames` | Frame-oriented, not continuous server capture. Frames are transient: only derived metadata and the frame SHA-256 are written. |
| Scalable deployment | Initially a `CV_WORKER_THREADS` pool; replaced by Postgres + Redis Streams + replicaable services in the Docker Compose deployment | CPU-only scale-out. SQLite/in-process mode remains for development; true multi-replica deployment requires Postgres and Redis. See the 2026-11-30 deployment section below. |

Both checkpoints are provisioned once by `validate_models.py` and never fetched at
runtime. The gate now records 8 sections with `failures: none`; the smoke test
runs 13 modules plus a PDF in 207 s on the final verification run. Unit tests
are now 86 and load no model. The orchestration changes were validated by the
full test suite, the Day 0 gate, the smoke test and the frontend
`tsc --noEmit && vite build`.

## Scalable deployment (2026-11-30, follow-up)

The user confirmed Docker Compose, self-hosted free models, all media allowed,
and "fast batch" rather than continuous CCTV capture. The earlier thread pool
was therefore not hardened in place; a real multi-replica architecture was
added while preserving the local SQLite path.

| Choice | Decision | Evidence / limitation |
|---|---|---|
| System of record | Postgres when `CV_DATABASE_URL` is set; SQLite otherwise | Multi-writer custody and job claims need Postgres MVCC. The same append-only audit and evidence-immutability triggers are installed on both engines. |
| Queue | Redis Streams notifications plus Postgres job rows | Redis is an accelerator, not the source of truth. Lost notifications are repaired by periodic `QUEUED` scans; jobs survive Redis/API restarts. |
| Claiming | `FOR UPDATE SKIP LOCKED` and a partial unique index on active evidence/module jobs | Two worker replicas cannot run one job; two API replicas cannot enqueue duplicates. SQLite stays process-local. |
| Recovery | Stale `RUNNING` jobs are requeued in distributed mode | Local mode still fails them, preserving the earlier fail-closed demo behaviour. Recovery writes an audit event. |
| Services | `api`, `stream`, and `worker` are separate Compose services; `init` bootstraps schema | API replicas never run inference. Stream replicas own CCTV traffic. Workers can be scaled independently. |
| CCTV | Added bounded `/api/cctv/batches` and moved inference off the async event loop | Fast batch only. No RTSP sampler, tracker, or continuous multi-camera state is claimed. |
| Storage | Shared Docker volume for originals/derived artifacts and host-mounted model weights | Simple on one host. A future S3/MinIO object store would require a storage adapter, not just a volume change. |
| Cost | Self-hosted open-weight models only | No cloud API fees or evidence upload in the implemented stack. Hardware, power, and storage remain real costs. |

`docker compose config --quiet` passed. An actual image build was attempted but
could not run because the Docker Desktop Linux daemon was not available in this
environment; no built-image claim is made.

A later deployment run exposed two Compose defects, both fixed: scaled API and
stream replicas each tried to bind host port 8000, and the shared image-level
healthcheck made the HTTP-less worker unhealthy. An Nginx gateway is now the
only host-port listener, API/stream replicas expose port 8000 internally, and
the worker explicitly disables healthchecks.

This makes the "scalable forensic deployment" theme deployable on one Docker
host with independent replica counts. It does **not** make the system a
production forensic platform: latency is unchanged, model validation is absent,
and continuous real-time CCTV remains out of scope.

## Local chat runtime fix (2026-12-01)

Case chat returned HTTP 500 on the Docker deployment even though the browser was
online. The API log showed the failure was local, not network-related:
`transformers` imports `torchaudio` while loading Qwen, and the container had a
PyPI `torchaudio` wheel linked against CUDA 13 (`libcudart.so.13`). The image is
CPU-only, so the import aborted before any answer was generated.

The fix installs `torch`, `torchvision`, and `torchaudio` together from the CPU
PyTorch wheel index, then verifies `torch.cuda.is_available()` is false at build
time. Qwen still loads with `local_files_only=True`; there is no cloud fallback.
The 8 GB target also could not fit Qwen 0.5B in float32 alongside Docker,
Postgres, the worker, and the browser, so chat weights load in bfloat16 with
`low_cpu_mem_usage=True`. A cold first answer is slower than subsequent answers,
but the model remains resident after loading.

The container and `local_models.py` now also set `HF_HUB_OFFLINE`,
`HF_HUB_DISABLE_TELEMETRY`, and `TRANSFORMERS_OFFLINE` before Transformers loads,
so even Hugging Face's non-inference telemetry call is suppressed. A local-model
failure returns HTTP 503 with a clear checkpoint/runtime message instead of an
opaque 500. Verified end to end through nginx: login, case list, and a grounded
Qwen answer with the decision-support disclaimer.

Also cleaned in this pass: short JWT defaults that emitted
`InsecureKeyLengthWarning`, transient Redis `XREADGROUP` timeouts being logged as
full worker tracebacks, a Postgres `init_db()` race between the init/API/stream
containers (now serialised by a fixed advisory transaction lock), stale nginx
upstream IPs after a container recreate (now re-resolved through Docker DNS), and
the login password field now has a keyboard-accessible show/hide control. Old
failed jobs caused by the torchaudio fault were requeued after confirming they
had no result rows.

## Blueprint explainer edition

`BLUEPRINT.md` was rewritten as an as-built, evaluator-friendly guide rather
than a historical delivery plan. It now includes a plain-language glossary,
six architecture figures, a purpose-and-relationship map for every major
technology, an eleven-module catalog, a shared-model architecture, evaluator
questions, and explicit claim-discipline rules. The print-ready Explained
edition keeps the filename `Crime-Vision-AI-Blueprint-v2.0.pdf` and supersedes
the earlier plan-style v2.0 document. Two documentation inaccuracies found
during this pass were also corrected: `face_match` emits `faces.a`/`faces.b`,
and the spectral path uses a 48 kHz decoded signal while Whisper handles its
own resampling.

## References

Verified: Tamer et al., *SciNexuses* 3:138–151, DOI 10.61356/j.scin.2026.3679;
P. A. Rao (2026), DOI 10.69968/agph.2026.1861.320-330; SCRFD
(arXiv:2105.04714). Unverifiable v1 citations were removed from
`BLUEPRINT.md` §20 rather than guessed.
