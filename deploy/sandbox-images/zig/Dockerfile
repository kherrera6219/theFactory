FROM python:3.11-slim@sha256:9a7765b36773a37061455b332f18e265e7f58f6fea9c419a550d2a8b0e9db834

# Pinned Zig 0.13.0 compiler for both executing Zig deliverables and running
# `zig test`. Replaces the floating euantorano/zig:master image whose stdlib
# drifted ahead of standard Zig 0.13 APIs.
ADD --checksum=sha256:d45312e61ebcc48032b77bc4cf7fd6915c11fa16e4aad116b66c9468211230ea \
    https://ziglang.org/download/0.13.0/zig-linux-x86_64-0.13.0.tar.xz \
    /tmp/zig.tar.xz
RUN python -c "import tarfile; tarfile.open('/tmp/zig.tar.xz', 'r:xz').extractall('/opt')" \
    && mv /opt/zig-linux-x86_64-0.13.0 /opt/zig \
    && rm -f /tmp/zig.tar.xz \
    && /opt/zig/zig version \
    && chmod -R a+rX /opt/zig
COPY run-tests /opt/factory/run-tests
RUN chmod 0555 /opt/factory/run-tests

ENV PATH="/opt/zig:${PATH}"

LABEL org.opencontainers.image.title="thefactory sandbox-zig" \
      org.opencontainers.image.description="Pinned Zig 0.13.0 runtime and offline zig test runner for runtime QC"
