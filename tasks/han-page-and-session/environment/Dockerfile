FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        fontconfig fonts-noto-cjk fonts-liberation2 gcc libc6-dev libfontconfig-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV FONTCONFIG_FILE=/app/fonts.conf LC_ALL=C.UTF-8
COPY probe.c ./
RUN gcc -std=c11 -Wall -Wextra -O2 -o probe probe.c -lfontconfig
COPY fonts.conf 50-omarchy.conf ./
