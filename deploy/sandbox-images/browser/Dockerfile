FROM mcr.microsoft.com/playwright:v1.66.1-noble@sha256:6e51ecafc37cbc4a35e851b5610767561f89e7f0de7d2e91032b74a24f854199

# Headless Chromium visual, user-journey, workflow replay, and Web Audio QC runner.
# Serves only /workspace over loopback 127.0.0.1 and runs strictly inside
# SANDBOX_SECURITY_FLAGS (--user=65534:65534 --network=none --read-only
# --tmpfs=/tmp:size=64m,mode=1777,exec --memory=512m --cap-drop=ALL).
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /opt/factory/browser
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund \
    && npm cache clean --force \
    && rm -rf /usr/lib/node_modules/npm /usr/local/lib/node_modules/npm /usr/bin/npm /usr/bin/npx /usr/local/bin/npm /usr/local/bin/npx \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
COPY visual-qc /opt/factory/visual-qc
COPY workflow-replay /opt/factory/workflow-replay
COPY run-tests /opt/factory/run-tests
RUN chmod 0555 /opt/factory/visual-qc /opt/factory/workflow-replay /opt/factory/run-tests
WORKDIR /

LABEL org.opencontainers.image.title="thefactory sandbox-browser" \
      org.opencontainers.image.description="Offline headless Chromium visual, user-journey, workflow replay, and Web Audio QC runner"
