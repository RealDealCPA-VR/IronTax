# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    IRONTAX_HOME=/data/home \
    IRONTAX_CLIENTS=/data/clients \
    IRONTAX_SERVER_MODE=1 \
    IRONTAX_REQUIRE_AUTH=1 \
    IRONTAX_REQUIRE_ENCRYPTION=1 \
    IRONTAX_ZERO_DATA_RETENTION=1 \
    IRONTAX_ALLOWED_HOSTS=localhost,127.0.0.1,irontax \
    GUNICORN_CMD_ARGS="--workers 2 --threads 4 --timeout 180 --graceful-timeout 30 --error-logfile -"

# poppler-utils provides pdftotext for PDF text extraction and IRS source snapshot checks
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Create non-root runtime user (uid/gid 10001) and writable /data tree
RUN groupadd -g 10001 irontax \
    && useradd -u 10001 -g 10001 -m -d /home/irontax -s /usr/sbin/nologin irontax \
    && mkdir -p /data/home /data/clients /data/watch /data/extract \
    && chown -R 10001:10001 /data \
    && chmod 700 /data /data/home /data/clients /data/watch /data/extract

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir ".[pdf,crypto,llm,server]"

USER 10001:10001

EXPOSE 8765
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; hosts=[h.strip() for h in os.environ.get('IRONTAX_ALLOWED_HOSTS','127.0.0.1').split(',') if h.strip() and h.strip()!='*']; host=hosts[0] if hosts else '127.0.0.1'; req=urllib.request.Request('http://127.0.0.1:8765/api/health', headers={'Host': host}); r=urllib.request.urlopen(req, timeout=4); assert r.status==200"

# Gunicorn reads GUNICORN_CMD_ARGS (tunable in .env); rest.py already emits structured JSON access logs to stderr
CMD ["gunicorn", "--bind", "0.0.0.0:8765", "irontax.rest:wsgi_app"]
