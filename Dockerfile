# CourseDeck API and job worker (one image, two commands in compose.yaml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models \
    HF_HUB_DISABLE_TELEMETRY=1 \
    COURSEDECK_SEARCH_CACHE_WRITE=0 \
    COURSEDECK_RERANK_WAIT_S=2

WORKDIR /app

# CPU-only torch first (no CUDA wheels: several GB smaller), then the project's dependencies.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY pyproject.toml README.md ./
COPY src ./src
# editable: the code finds prompts/ and data/ relative to the repository root (/app)
RUN pip install -e .

# Only what the running service reads: prompts, the chunk file, the embedding and rerank
# caches (the index is built from them at first start), the MCP server's data.
COPY prompts ./prompts
COPY data/rag/chunks.jsonl ./data/rag/chunks.jsonl
COPY data/rag/index/embeddings.npz data/rag/index/rerank.json ./data/rag/index/
COPY data/mcp ./data/mcp

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /models /app/outbox \
    && chown -R app:app /app/data/rag/index /models /app/outbox
USER app

EXPOSE 8000
# The port opens only after the start-up warm-up (search index and both models, about 20 s;
# the very first start also downloads the models, about 4.5 GB): until then the check fails
# without counting, and the container is healthy from its first answer.
HEALTHCHECK --interval=15s --timeout=5s --start-period=600s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health', timeout=4)"
CMD ["uvicorn", "coursedeck.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
