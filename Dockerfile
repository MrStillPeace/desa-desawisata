FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependensi Python (layer terpisah agar cache build efisien)
COPY requirements.txt .
RUN pip install -r requirements.txt

# Kode aplikasi & dokumen PDF resmi
COPY app/ ./app/
COPY db/ ./db/
COPY eval/ ./eval/
COPY tests/ ./tests/
COPY docs/ ./docs/
COPY data/seed.sql ./data/seed.sql

# Lokasi default vector store ChromaDB (di-mount sebagai volume oleh docker-compose)
ENV DOCS_DIR=/app/docs \
    CHROMA_PATH=/data/chroma
RUN mkdir -p /data/chroma

EXPOSE 8000

# FastAPI + auto-ingest saat startup + polling bot Telegram (lihat app/main.py)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
