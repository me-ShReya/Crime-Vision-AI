# syntax=docker/dockerfile:1

# --- Frontend build ---------------------------------------------------------
FROM node:20-alpine AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Backend runtime --------------------------------------------------------
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    CV_WEIGHTS_DIR=/app/backend/weights \
    CV_VAULT_DIR=/app/backend/evidence_vault

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg libgomp1 libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements-docker.txt /app/backend/requirements-docker.txt
# transformers imports torchaudio while loading Qwen, and SpeechBrain uses it
# for the 1:1 voice path. Install the CPU wheel explicitly; a PyPI torchaudio
# wheel can link against CUDA 13 and make local chat fail at runtime with
# "libcudart.so.13: cannot open shared object file".
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
        torch torchvision torchaudio \
    && pip install --no-cache-dir -r /app/backend/requirements-docker.txt \
    && python -c "import torch, torchvision, torchaudio; assert not torch.cuda.is_available(), 'CPU-only image expected'"

# Runtime inference is local-only. Keep these below the dependency layer so
# changing offline policy never invalidates the cached CPU wheel install.
ENV HF_HOME=/app/backend/weights/hf \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
    TRANSFORMERS_OFFLINE=1

COPY backend/ /app/backend/
COPY --from=frontend /ui/dist/ /app/frontend/dist/

RUN mkdir -p /app/backend/weights /app/backend/evidence_vault /app/backend/datasets \
    /app/backend/identity/incoming /app/backend/identity/enrolled

EXPOSE 8000
# No image-level HEALTHCHECK: api/stream define one in Compose. A worker built
# from this image does not serve HTTP, so an inherited curl check would mark it
# unhealthy.

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
