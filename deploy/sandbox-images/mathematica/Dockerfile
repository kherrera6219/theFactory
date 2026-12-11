FROM mathicsorg/mathics:latest@sha256:4c6b5cbe02f38ed8980fd4acbac91bb5ac8f3538cafb8c43150d30ca3090fb4e

# Mathics3's upstream image sets USER ubuntu and installs editable packages
# under /home/ubuntu (mode 0750), so running under the hardened --user=65534:65534
# fails to import `mathics` at all. Opening read+execute permissions keeps the
# exact same non-root, read-only, cap-dropped sandbox containment intact.
USER root
RUN chmod a+rX /home/ubuntu
COPY run-tests /opt/factory/run-tests
RUN chmod 0555 /opt/factory/run-tests
USER ubuntu

LABEL org.opencontainers.image.title="thefactory sandbox-mathematica" \
      org.opencontainers.image.description="Pinned Mathics3 Wolfram-subset runtime and offline runner for runtime QC"
