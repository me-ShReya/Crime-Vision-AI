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
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
        torch torchvision \
    && pip install --no-cache-dir -r /app/backend/requirements-docker.txt

COPY backend/ /app/backend/
COPY --from=frontend /ui/dist/ /app/frontend/dist/

RUN mkdir -p /app/backend/weights /app/backend/evidence_vault /app/backend/datasets \
    /app/backend/identity/incoming /app/backend/identity/enrolled

EXPOSE 8000
# No image-level HEALTHCHECK: api/stream define one in Compose. A worker built
# from this image does not serve HTTP, so an inherited curl check would mark it
# unhealthy.

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
