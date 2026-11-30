# Reference media drop zone

This folder is **git-ignored on purpose**: faces and voices are biometric data
and must never be committed. Only this README is tracked.

Create two files here before enrolling (both are plain JSON):

`CONSENT.json`

```json
{
  "subject": "self",
  "consent_given": true,
  "purpose": "offline demonstration identity verification",
  "signed_at": "YYYY-MM-DD",
  "withdrawable": true,
  "note": "I voluntarily provide these face and voice references for this local demo."
}
```

`profile.json`

```json
{
  "display_name": "Your Name",
  "details": {
    "role": "Demo participant",
    "note": "Self-declared demo profile — not an official criminal record."
  }
}
```

Then add reference media:

```
face/    3+ images or videos, each containing only your face
voice/   2+ clips or videos with a few seconds of clean speech
```

Mixed-subject references are refused. Group photos are skipped with a warning.
Run `backend/scripts/enroll_identity.py` when done; see `../README.md` for scope
and revocation.
