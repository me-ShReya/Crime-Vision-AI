# Scalable forensic deployment

This document describes the multi-replica deployment added for CPU-only,
self-hosted operation. It is a **fast-batch forensic decision-support system**,
not a continuous real-time video platform and not a validated evidentiary
product.

## Architecture

```
Browser > gateway (nginx, host :8000)
              > api (replicas) > Postgres (custody, jobs, results, audit)
                                      
                                       atomic claim (FOR UPDATE SKIP LOCKED)
              > stream (replicas) 
                     CCTV fast-batch / WebSocket frames

                             Redis Stream notifications
                                      
                                 worker (replicas)
                                      
                        shared evidence vault + model cache
```

- **Postgres** is the system of record. Audit rows and evidence hashes are
  protected by database triggers in both SQLite and Postgres modes.
- **Redis Streams** carry job notifications only. The durable job is the
  Postgres row, so a Redis outage slows dispatch but does not lose work.
- **Gateway** is the only service bound to the host port. It load-balances API
  and stream replicas, and proxies WebSocket upgrades. This avoids port
  conflicts when replicas are scaled.
- **API replicas** validate requests, enforce custody, write job rows, and
  publish notifications. They do not run inference.
- **Worker replicas** claim jobs atomically, run one pipeline per module lock,
  persist results, and requeue stale jobs after a crash.
- **Stream replicas** handle CCTV REST/WebSocket traffic and keep inference off
  the async event loop. They share the same vault and YOLO lock discipline.
- **Weights** are mounted from `backend/weights`; they must be provisioned once
  with `backend/scripts/validate_models.py` before first inference.

## Prerequisites

- Docker Engine 24+ and Docker Compose v2.
- CPU only. No CUDA image, no GPU device reservation, no hosted model API.
- Provisioned local checkpoints in `backend/weights` (InsightFace, YOLO,
  Whisper, deepfake, BLIP, Qwen, ECAPA).
- A strong `CV_JWT_SECRET` and a non-default `CV_POSTGRES_PASSWORD` for anything
  beyond a local demo.

Copy `.env.example` to `.env` and edit it:

```powershell
Copy-Item .env.example .env
```

## Start

Run every command from the project root (`D:\D DRIVE DATA\My Projects\Crime Vision AI`).
If you previously scaled services with fixed host ports, remove the stale
containers first:

```powershell
docker compose down --remove-orphans
docker compose up -d --build
docker compose ps
```

Scale replicas:

```powershell
docker compose up -d --build --scale api=2 --scale worker=3 --scale stream=2
```

Only the gateway binds host port 8000, so scaling API/stream replicas no longer
causes `port is already allocated`.

Seed demo users and cases without running models:

```powershell
docker compose --profile demo run --rm seed
```

Run the real analysis jobs in the background through the normal API; workers
pick them up from Postgres.

## Verify

```powershell
curl http://localhost:8000/health
curl -H "Authorization: Bearer <token>" http://localhost:8000/api/system/deployment
```

`system/deployment` reports:

- `mode`: `local` or `distributed`
- `broker`: `in-process` or `redis-streams`
- `database`: `sqlite` or `postgresql`
- `queue_depth`: count of durable `QUEUED` rows
- `model_locks`: which module locks are currently held

## CCTV fast batch

```http
POST /api/cctv/batches
{
  "case_id": 1,
  "camera": "gate-01",
  "frames": ["<base64-jpeg>", "<base64-jpeg>", "<base64-jpeg>"]
}
```

The batch is bounded by `CV_CCTV_MAX_FRAMES_PER_BATCH` (default 4). Frames are
analysed sequentially off the event loop; the response contains per-frame YOLO
detections, frame SHA-256, latency, and a decision-support disclaimer. Frames
are never written as originals. Each result is written as an immutable JSON
event file in the shared vault.

`WS /api/ws/cctv/{case_id}?token=...` remains available for interactive frame
submission. It is still frame-oriented, not continuous RTSP ingest. Add an
external RTSP/FFmpeg sampler if camera capture is required; that component is
not included.

## Failure and recovery

- A job is claimed in one transaction with `FOR UPDATE SKIP LOCKED`; two workers
  cannot run the same job.
- A crash leaves the job `RUNNING`. Startup sweeps mark it `QUEUED`, clear the
  claim, and republish it.
- Redis notifications can be lost safely. Workers periodically scan for
  `QUEUED` rows and republish them.
- The partial unique index `uq_jobs_active` prevents duplicate active jobs when
  two API replicas receive the same submission.
- Derived artifacts are content-addressed by case/evidence and written to the
  shared vault. Originals remain read-only and hash-checked at ingest.

## Limits

- CPU inference latency is unchanged by adding replicas. BLIP image captions (Salesforce/blip-image-captioning-base, local), Qwen
  chat, and fusion remain multi-second operations.
- Each worker process holds its own model singletons. Multiple replicas
  duplicate model memory; this is deliberate CPU scale-out, not GPU offload.
- Per-module locks serialise the same model inside one process. Cross-process
  model duplication is safe because each process has separate memory.
- No autoscaler, Kubernetes manifests, S3/MinIO object store, RTSP ingest,
  tracking, or court-defensible model validation is included.
- "Zero cost" means no paid API calls. Hardware, power, storage, and operator
  time are still real costs.
