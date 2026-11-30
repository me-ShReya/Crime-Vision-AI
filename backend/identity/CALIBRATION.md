# Identity calibration (demonstration only)

Generated 2026-11-30 from the current consented enrollment.
Scores only; no media, embeddings or filenames are stored here.

## Face (ArcFace R50)

| Set | Min | Mean | Max |
|---|---|---|---|
| Same subject (leave-one-out) | 0.754 | 0.788 | 0.809 |
| Synthetic unrelated faces | -0.025 | -0.015 | 0.002 |

Thresholds: match **0.50**, inconclusive **0.35**.

## Voice (SpeechBrain ECAPA-TDNN)

| Set | Min | Mean | Max |
|---|---|---|---|
| Same subject (leave-one-out) | 0.622 | 0.707 | 0.739 |
| Unrelated speakers | 0.026 | 0.079 | 0.146 |

Thresholds: match **0.50**, inconclusive **0.35**.

## Limits

- Same-subject scores come from leave-one-out over a handful of
  compressed WhatsApp references; this is a demonstration calibration,
  not a forensic validation.
- Unrelated faces are synthetic StyleGAN portraits. Unrelated speech is
  two public SpeechBrain examples and one synthetic SAPI voice; it is
  not a representative impostor cohort.
- Every score is reported as decision support. A match is not proof of
  identity and a non-match is not proof of impersonation.

## Rejected model

An ONNX conversion of the same ECAPA checkpoint was rejected: its
embeddings were nearly orthogonal to the official model and unrelated
speakers scored up to 0.87, which would have produced false accepts.
