FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash grep coreutils \
    && rm -rf /var/lib/apt/lists/*
COPY bin/omarchy-update-system-pkgs-when-conflicted /app/bin/omarchy-update-system-pkgs-when-conflicted
RUN chmod 755 /app/bin/omarchy-update-system-pkgs-when-conflicted
