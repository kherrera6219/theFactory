# Stage 1: install Python dependencies into a virtual environment
FROM python:3.11-slim-bookworm@sha256:721dc13fd1be0a771e54b72097634291d628d0007dee9da777e2ce676a9c998f AS builder
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN pip install --no-cache-dir --upgrade "pip>=26.1.2" "setuptools>=83.0.0"
COPY services/orchestrator/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: lean runtime image — no pip, no build artefacts
FROM python:3.11-slim-bookworm@sha256:721dc13fd1be0a771e54b72097634291d628d0007dee9da777e2ce676a9c998f
WORKDIR /app
ENV PATH=/opt/venv/bin:$PATH
COPY --from=builder /opt/venv /opt/venv
COPY services/orchestrator /app
COPY shared_runtime /app/shared_runtime
ENV PYTHONPATH=/app:/app/shared_runtime
COPY schemas /app/schemas
COPY protocol /app/protocol
COPY knowledge/packs /app/knowledge/packs
# aim_generator.py imports pod_worker.language_extractor for source-code
# concept/import extraction (AIM generation for ANALYZE_ONLY/PORT/
# DEBUG_REPAIR/SECURITY_HARDEN/REDUCE_DEPENDENCIES missions). Only the
# extractor package is needed here, not pod-worker's own service entrypoint
# or its requirements — the extractor modules have no external dependencies
# beyond the standard library, with optional AST libraries (esprima,
# javalang) that gracefully degrade to regex-only extraction when absent.
COPY services/pod-worker/pod_worker /app/pod_worker
# RQCA runtime QC and behavioural-equivalence verification execute generated
# code inside a hardened, throwaway SIBLING container (see sandbox_exec.py).
# Only the Docker *client* belongs here -- the daemon stays on the host and is
# reached through a socket mounted by compose. Copied from the official CLI
# image rather than installed via apt, so no package repository or GPG key is
# added to this image.
#
# The compose plugin is deliberately NOT copied. Container scanning attributed
# 103 alerts to that one binary -- 2 critical and 41 high -- against 46 for the
# CLI itself, and it exists only to serve RQCA's multi-container path, which
# nothing reaches by default (that needs a testdata manifest declaring
# `multi_container`, and the testdata agent is off). Shipping ~150 CVEs to keep
# an unreachable branch alive is a bad trade; the path now reports honestly that
# compose is unavailable. Track the CLI's own major rather than pinning old --
# 27-cli was two majors behind the daemon it talks to.
# Pinned by multi-arch index digest (docker:29-cli 29.10.2-cli). Update this
# digest intentionally when upgrading to a newer Go/CLI rebuild; do not vendor
# a second docker binary.
COPY --from=docker:29-cli@sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439 /usr/local/bin/docker /usr/local/bin/docker
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates liblzma5 nodejs npm \
    && apt-get upgrade -y --no-install-recommends ca-certificates liblzma5 \
    && python -m pip install --no-cache-dir --upgrade "pip>=26.1.2" "setuptools>=83.0.0" "wheel>=0.46.2" \
    && (/usr/local/bin/python -m pip uninstall -y pip setuptools wheel || true) \
    && rm -rf \
        /usr/local/lib/python3.11/ensurepip \
        /usr/local/lib/python3.11/site-packages/pip* \
        /usr/local/lib/python3.11/site-packages/setuptools* \
        /usr/local/lib/python3.11/site-packages/wheel* \
        /usr/local/lib/python3.11/site-packages/pkg_resources* \
        /usr/local/lib/python3.11/site-packages/_distutils_hack* \
        /usr/local/lib/python3.11/site-packages/distutils-precedence.pth \
        /usr/local/bin/pip* \
        /usr/local/bin/wheel* \
        /var/lib/apt/lists/* \
    && useradd --system --create-home --uid 10001 appuser \
    && mkdir -p /data/knowledge-packs \
    && chown -R appuser:appuser /app /data/knowledge-packs
USER appuser
# Liveness probe: /health returns 200 whenever the process is serving, even if
# an optional service (Qdrant/Neo4j/object storage) is unavailable. Container
# health must reflect process liveness, not full readiness — /readyz (which
# also gates on optional services and consumer startup) is used by orchestration
# readiness probes, not as the restart/dependency signal.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health')" || exit 1
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8001"]
