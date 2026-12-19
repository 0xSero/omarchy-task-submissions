FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV DEBIAN_FRONTEND=noninteractive
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        make \
        pkg-config \
        libusb-1.0-0-dev \
        libc6-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN mkdir -p /app/src /app/plugin/i18n /app/udev
COPY --chmod=0644 Makefile LICENSE /app/
COPY --chmod=0644 src/awelc.c src/awelc.h src/main.c src/state.c src/state.h /app/src/
COPY --chmod=0644 plugin/BarWidget.qml plugin/manifest.json /app/plugin/
COPY --chmod=0644 plugin/i18n/en.json /app/plugin/i18n/en.json
COPY --chmod=0644 udev/99-alien-lights.rules /app/udev/99-alien-lights.rules
