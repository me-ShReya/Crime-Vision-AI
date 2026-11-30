# Training datasets (drop zone)

This directory is **offline training input only**. The API never reads it and
no file here is a case exhibit. Runtime remains fully offline; Kaggle downloads
happen once, during setup, and the resulting files are hashed into a manifest.

## Unlabeled ZIPs

If the downloaded archives have random filenames, drop them into
`backend/datasets/incoming/` **without extracting** and run:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\inspect_dataset_zips.py
```

The inspector reads ZIP metadata only (and small text headers for CSV/YAML). It
never extracts files, and it refuses archives containing absolute paths or
`../` traversal entries. It writes `incoming/inspection.json` with a
`proposed_module`, a confidence level, and the evidence for each guess.

**The proposal is not authority to train.** Confirm or correct every
`proposed_module` in `inspection.json` first. Only after that are archives
extracted into the layout below and validated by `prepare_datasets.py`.

## Required layout

Create one run folder per module:

```
backend/datasets/
  image_verify/<run>/
    SOURCE.json
    images/synthetic/*.{jpg,png,webp}
    images/real/*.{jpg,png,webp}
  face_match/<run>/
    SOURCE.json
    identities/<identity_id>/*.{jpg,png,webp}
  video_scan/<run>/
    SOURCE.json
    data.yaml                       # names: [scissors, baseball bat]
    images/{train,val}/*.jpg
    labels/{train,val}/*.txt        # YOLO: class x_center y_center w h (0-1)
  audio_scan/<run>/
    SOURCE.json
    clips/synthetic/*.{wav,mp3,m4a}
    clips/human/*.{wav,mp3,m4a}
  genetic_screen/<run>/
    SOURCE.json
    profiles.csv                    # profile_id, 41 marker columns, label
```

`<run>` is any short id, e.g. `kaggle_v1`. Add files, add `SOURCE.json`, then
run:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\prepare_datasets.py
```

That writes `manifest.json` per run with SHA-256, deterministic train/val/test
splits, de-duplication checks, and the attestation. **No trainer will read a
run without a valid manifest.**

## SOURCE.json (required per run)

```json
{
  "source": "Kaggle: <dataset-slug>",
  "license": "CC BY 4.0",
  "url": "https://www.kaggle.com/datasets/<owner>/<slug>",
  "retrieved_at": "2026-11-29",
  "contains_real_people": true,
  "consent_verified": true,
  "demo_safe": false,
  "notes": "Research use; not used in demo fixtures."
}
```

Rules enforced by the validator:

- `contains_real_people: true` requires `consent_verified: true`, **unless**
  the run is explicitly `training_research_only: true`.
- `training_research_only: true` is allowed with unverified consent only when
  `demo_safe: false`; the run is then tagged research-only and its images must
  never be used as demo fixtures.
- `demo_safe: true` requires `contains_real_people: false` — demo media must
  never contain a real person's face.
- Missing or unverifiable licence/source is rejected. Do not guess.

Kaggle datasets often contain identifiable faces under research-only terms.
Those are acceptable as *training input* if the licence permits it and they are
kept out of the demo. They are **not** acceptable as demo fixtures.

## Target counts (~1,000 per module)

| Module | Suggested inputs | Notes |
|---|---|---|
| `image_verify` | 500 synthetic + 500 real (more is better) | Split by source/generator, not by file, to avoid leakage. |
| `face_match` | 20+ synthetic identities × ~50 images | Pair sampler produces ~1,000 same/different 1:1 pairs. No real identities, no gallery. |
| `video_scan` | 1,000 annotated frames | Empty `.txt` = negative frame. Only `scissors` / `baseball bat` trigger flags. |
| `audio_scan` | 500 TTS + 500 consented human clips | Whisper stays transcription-only; a trained head would change provenance. |
| `genetic_screen` | 1,000 synthetic profile rows | Real genotype/phenotype pairs are sensitive; prefer simulated profiles with declared labels. |

## What training changes

A trained replacement is not a drop-in config flip. For each module you must
also update:

1. `provenance` in the pipeline and `/api/system/models` — e.g.
   `trained:<dataset-id>`, never `published-coefficients` or an unqualified
   "validated" claim.
2. Thresholds in `app/config.py`, recalibrated on a held-out set.
3. `DECISIONS.md` and `BLUEPRINT.md` with dataset size, licence, limitations.
4. A gate that requires the candidate to beat the current checkpoint on the
   **same** held-out fixtures before it is selected.

Case evidence is never training input by default. Doing that would need
explicit authorization, case isolation, an audit event, and a case-specific
model label.
