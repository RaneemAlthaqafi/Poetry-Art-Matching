# Backend image. The poetry library is built inside the image (first stage), so the dataset
# never has to live in the repository or on the developer's machine.
#   docker compose up --build

# -- 1. poetry library: download Ashaar in batches, build library.db, discard the raw files --------
FROM python:3.12-slim AS library
WORKDIR /app
RUN pip install --no-cache-dir --pre pyarrow huggingface-hub pydantic-settings dhad
COPY app/config.py app/
COPY app/poetry app/poetry
RUN python -m app.poetry.build_library && ls -lh data/library.db

# -- 2. API ---------------------------------------------------------------------------------------
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 HF_HOME=/app/data/hf
RUN apt-get update && apt-get install -y --no-install-recommends libsndfile1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir --pre -r requirements.txt \
 && pip uninstall -y onnxruntime-gpu || true \
 && pip install --no-cache-dir --force-reinstall --no-deps onnxruntime
COPY app app
COPY scripts scripts
COPY --from=library /app/data/library.db /app/library/library.db
ENV LIBRARY_FILE=/app/library/library.db
# models (embedding, TTS) download on first start into the hf volume
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WORKERS:-2}"]
