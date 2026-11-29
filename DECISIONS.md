# Decision log — Crime Vision AI

Every choice below was made against a measured constraint on this machine, not
against a vendor claim. The date is 2026-11-29 unless noted.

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

Source: `backend/weights/day0_gate.json`, Python 3.11.9 / AMD64 / Intel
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
live.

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

## References

Verified: Tamer et al., *SciNexuses* 3:138–151, DOI 10.61356/j.scin.2026.3679;
P. A. Rao (2026), DOI 10.69968/agph.2026.1861.320-330; SCRFD
(arXiv:2105.04714). Unverifiable v1 citations were removed from
`BLUEPRINT.md` §20 rather than guessed.
