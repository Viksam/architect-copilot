# Adaptive Retail Layout Co-pilot — container image.
#
# Builds a lean image that serves the FastAPI app via uvicorn. chromadb and
# onnxruntime ship prebuilt wheels for python:3.11-slim, so no compiler
# toolchain is required and the image stays small.
FROM python:3.11-slim

WORKDIR /app

# Install Python dependencies first to maximize Docker layer caching.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Application code, prompts, source documents, and project metadata.
COPY src/ ./src/
COPY prompts/ ./prompts/
COPY Resources/ ./Resources/
COPY pyproject.toml ./

# Make the `copilot` package importable.
ENV PYTHONPATH=/app/src

# Optional: build the local ChromaDB index at build time. Mock embeddings work
# with no GCP credentials, so this stays fully offline. Uncomment to bake the
# index into the image, or run the same command at deploy time instead:
#   RUN python -m copilot.ingestion.ingest --resources ./Resources

# Cloud Run provides $PORT; default to 8080 locally.
EXPOSE 8080

# Shell form so $PORT expands at runtime.
CMD exec uvicorn copilot.api.main:app --host 0.0.0.0 --port ${PORT:-8080}
