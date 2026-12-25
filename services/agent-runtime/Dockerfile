# Stage 1: install Python dependencies into a virtual environment
FROM python:3.11-slim-bookworm@sha256:721dc13fd1be0a771e54b72097634291d628d0007dee9da777e2ce676a9c998f AS builder
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN pip install --no-cache-dir --upgrade "pip>=26.1.2" "setuptools>=83.0.0"
COPY services/agent-runtime/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Stage 2: lean runtime image — no pip, no build artefacts
FROM python:3.11-slim-bookworm@sha256:721dc13fd1be0a771e54b72097634291d628d0007dee9da777e2ce676a9c998f
WORKDIR /app
ENV PATH=/opt/venv/bin:$PATH
COPY --from=builder /opt/venv /opt/venv
COPY services/agent-runtime /app
COPY shared_runtime /app/shared_runtime
ENV PYTHONPATH=/app:/app/shared_runtime
COPY services/orchestrator/orchestrator /app/orchestrator
COPY schemas /app/schemas
COPY protocol /app/protocol
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends ca-certificates liblzma5 \
    && (python -m pip uninstall -y pip setuptools wheel || true) \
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
        /opt/venv/lib/python3.11/site-packages/pip* \
        /opt/venv/lib/python3.11/site-packages/setuptools* \
        /opt/venv/lib/python3.11/site-packages/wheel* \
        /opt/venv/lib/python3.11/site-packages/pkg_resources* \
        /opt/venv/lib/python3.11/site-packages/_distutils_hack* \
        /opt/venv/lib/python3.11/site-packages/distutils-precedence.pth \
        /opt/venv/bin/pip* \
        /opt/venv/bin/wheel* \
        /var/lib/apt/lists/* \
    && useradd --system --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8210/readyz')" || exit 1
CMD ["uvicorn", "agent_runtime.main:app", "--host", "0.0.0.0", "--port", "8210"]
