# Recorder for docs/demo.gif: VHS plus the exact Python the committed
# results were made with (3.12.15, see DECISIONS.md D13), so the GIF replays
# the same seed the same way. A tool image only, not a project dependency.
# Both base images are pinned by multi-arch index digest; `make` comes from
# Debian's package archive and is not version-pinned.
FROM python:3.12.15-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704 AS python

# ghcr.io/charmbracelet/vhs v2.0.0 (Debian 13, /usr/local empty)
FROM ghcr.io/charmbracelet/vhs@sha256:7aeb3b71e4bb872e0177b6945a622c252ee9ced46b7a0007ede1b96c557799ca
COPY --from=python /usr/local /usr/local
RUN apt-get update \
 && apt-get install -y --no-install-recommends make \
 && rm -rf /var/lib/apt/lists/*
