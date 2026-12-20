FROM mcr.microsoft.com/playwright:v1.52.0-noble@sha256:a021500a801bab0611049217ffad6b9697d827205c15babb86a53bc1a61c02d5

# Headless Chromium visual, user-journey, and Web Audio QC runner.
# Serves only /workspace over loopback 127.0.0.1 and runs strictly inside
# SANDBOX_SECURITY_FLAGS (--user=65534:65534 --network=none --read-only
# --tmpfs=/tmp:size=64m,mode=1777,exec --memory=512m --cap-drop=ALL).
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
WORKDIR /opt/factory/browser
RUN npm init -y >/dev/null 2>&1 \
    && npm install --omit=dev --no-audit --no-fund --save-exact playwright-core@1.52.0 esbuild@0.25.0 \
    && npm cache clean --force
COPY visual-qc /opt/factory/visual-qc
COPY run-tests /opt/factory/run-tests
RUN chmod 0555 /opt/factory/visual-qc /opt/factory/run-tests
WORKDIR /

LABEL org.opencontainers.image.title="thefactory sandbox-browser" \
      org.opencontainers.image.description="Offline headless Chromium visual, user-journey, and Web Audio QC runner"
