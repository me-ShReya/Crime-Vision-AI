# Enrolled identity (opt-in demo only)

This directory is **not case evidence**. It holds reference media for one
consenting participant so the demo can answer: "does this uploaded media match
the enrolled subject?" It is **1:1 verification, not identification** — there
is no gallery, no watchlist, and no 1:N search.

## What it does

- Face: SCRFD detects faces, ArcFace R50 embeds them, and the uploaded face is
  compared by cosine similarity to one averaged enrolled embedding.
- Voice: official SpeechBrain ECAPA-TDNN (CPU, PyTorch) embeds speech; the
  uploaded audio is compared by cosine similarity to one averaged enrolled
  embedding.
- Face and voice are reported independently. The profile is released **only**
  when every applicable channel verifies. An inconclusive or conflicting
  result releases no profile.
- The displayed profile is **self-declared demo data**. It is not an official
  criminal record, not a police database, and not a verdict.

## Provide these files

```
backend/identity/incoming/
  CONSENT.json        # explicit, signed consent for this demo
  profile.json        # display name + fields you want shown
  face/               # at least 3 images or video samples, each with ONE face
  voice/              # at least 2 audio clips or videos with speech
                      # (.wav, .mp3, .m4a, .flac, .ogg, .opus, or video)
```

Each reference image should contain **only your face**. Frames with multiple
faces (for example a group photo) are **skipped with a warning**, because the
detector cannot tell which face is yours and guessing could enroll the wrong
person. Frames with no face are skipped too. At least 3 usable single-face
references are still required, and enrollment is refused if the embeddings look
like they came from more than one person. Voice clips should be clean speech of
at least a few seconds; video files may be used as voice samples when they
contain speech.

Run:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\enroll_identity.py
```

This writes `backend/identity/enrolled/` with hashed source provenance and two
embedding files. Originals stay in `incoming/` and are never modified.

## Model and calibration

Face uses the InsightFace `buffalo_l` pack (SCRFD + ArcFace R50). Voice uses the
official `speechbrain/spkrec-ecapa-voxceleb` checkpoint. A fresh checkout needs
one online provisioning step; inference is offline afterwards:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\download_speaker_checkpoint.py
```

Current demonstration thresholds: face **0.50 / 0.35**, voice **0.50 / 0.35**
(match / inconclusive). On the current enrollment, leave-one-out measured face
0.754–0.809 and voice 0.622–0.739; unrelated synthetic faces scored
−0.025–0.002 and unrelated speech 0.026–0.146. See `CALIBRATION.md` for the
regeneratable record. These are not calibrated forensic thresholds.

## Revocation

Delete `backend/identity/enrolled/` and the reference media under `incoming/`.
The API then reports `IDENTITY_INCONCLUSIVE` with "no enrollment" until you
enroll again.

## Scope boundary

Case evidence is never used for enrollment. Enrollment media is never used as
case evidence. The 1:N search and real criminal-record lookup remain explicitly
out of scope.
