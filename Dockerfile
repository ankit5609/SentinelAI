# Root multi-stage Dockerfile optimized for Hugging Face Spaces (16 GB RAM Free, port 7860)
FROM node:20-slim AS frontend-build

WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch avoids multi-GB CUDA downloads
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY backend/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 --retries 6 -r requirements.txt

# Pre-cache HuggingFace models into the image so cold boot takes seconds
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
    SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2'); \
    CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"

COPY backend/app ./app
COPY backend/knowledge_base ./knowledge_base
COPY backend/artifacts ./artifacts
COPY --from=frontend-build /frontend/dist ./static

# Run with the same unprivileged UID locally and on Spaces.
RUN useradd -m -u 1000 sentinel && mkdir -p /app/logs /app/data /app/state \
    && chown -R 1000:1000 /app/logs /app/data /app/state /app/.cache
ENV HOME=/home/sentinel HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 INCIDENT_DB=/app/state/incidents.sqlite3
USER sentinel
EXPOSE 7860

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
