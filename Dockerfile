# GridSync regional node image. One container per region (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .
COPY config ./config
COPY scripts ./scripts

RUN useradd --create-home --uid 10001 gridsync && mkdir -p /app/data && chown gridsync /app/data
USER gridsync

HEALTHCHECK --interval=5s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"API_PORT\",\"8001\")}/health', timeout=2)"

ENTRYPOINT ["python", "-m", "gridsync.nodes"]
