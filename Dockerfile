# ============================================================================
# Stage 1: Build dependencies
# ============================================================================
FROM python:3.13-slim AS builder

WORKDIR /build

COPY requirements.txt requirements.lock.txt .
# Index PyPI configurable : le defaut reste pypi.org (clients). Utile pour
# builder derriere un miroir, ex. --build-arg PIP_INDEX_URL=https://mirror/simple/
ARG PIP_INDEX_URL=https://pypi.org/simple
# lxml : roue binaire imposee. Le stage builder n'a pas libxml2-dev ; si pip
# resout une version sans roue cp313, la compilation source echoue
# (constate le 29/11 : « Please make sure the libxml2 and libxslt ... »).
RUN pip install --no-cache-dir --prefix=/install --index-url "$PIP_INDEX_URL" --only-binary=lxml "lxml>=6.1,<7"
RUN pip install --no-cache-dir --prefix=/install --index-url "$PIP_INDEX_URL" -r requirements.lock.txt
# Encodage tiktoken embarque : pas de telechargement au runtime (rootfs read_only, hors-ligne).
ENV TIKTOKEN_CACHE_DIR=/install/share/tiktoken
# Non bloquant : sans acces au CDN (miroir PyPI seul), repli au runtime comme avant.
RUN mkdir -p "$TIKTOKEN_CACHE_DIR" && \
    PYTHONPATH="$(echo /install/lib/python3*/site-packages)" \
    python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')" \
    || echo "AVERTISSEMENT: encodage tiktoken non embarque"

# ============================================================================
# Stage 2: Lean runtime
# ============================================================================
FROM python:3.13-slim

# Python optimizations
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONOPTIMIZE=2 \
    TIKTOKEN_CACHE_DIR=/usr/local/share/tiktoken

ARG GIT_COMMIT=""
ENV GIT_COMMIT=$GIT_COMMIT

# Proxys de confiance pour X-Forwarded-For (lu par uvicorn) : reseaux prives
# uniquement (nginx du compose). Jamais "*" : sinon IP client usurpable.
# Plafond de connexions uvicorn (au-dela : 503, /health compris). Les flux SSE
# durent jusqu'a 300 s : 100 saturait vite. Le travail couteux reste borne par
# le limiteur applicatif par plan (core/concurrency.py). Surchargeable.
ENV UVICORN_LIMIT_CONCURRENCY=400
ENV FORWARDED_ALLOW_IPS="127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"

WORKDIR /app

# Install system dependencies for healthcheck and process management
RUN apt-get update && apt-get install -y --no-install-recommends \
    procps \
    wget \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy only installed packages from builder
COPY --from=builder /install /usr/local

# Copy application code
COPY core/ ./core/
COPY routes/ ./routes/
COPY sources/ ./sources/
COPY infra/ ./infra/
COPY admin/ ./admin/
COPY docs-users/ ./docs-users/
COPY VERSION ./
COPY agent.py server.py threads.py clients.py ./
COPY scripts/ ./scripts/
COPY migrations/ ./migrations/
COPY alembic.ini ./
COPY alembic/ ./alembic/

# Copy entrypoint
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

# Create data directory with correct permissions
RUN mkdir -p /app/data/logs && \
    chown -R 1000:1000 /app/data

USER 1000

EXPOSE 4500

# GET (et non --spider/HEAD, que /health refuse en 405) et IPv4 explicite
# (uvicorn ecoute en 0.0.0.0 ; « localhost » peut resoudre en ::1).
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD ["wget", "--no-verbose", "--tries=1", "-O", "/dev/null", "http://127.0.0.1:4500/health"]

ENTRYPOINT ["/docker-entrypoint.sh"]

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "4500", \
     "--loop", "uvloop", "--http", "httptools", \
     "--backlog", "128", \
     "--timeout-keep-alive", "65", "--timeout-graceful-shutdown", "10", \
     "--no-access-log", "--proxy-headers"]
