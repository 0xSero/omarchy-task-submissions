FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libjpeg-turbo-progs libvips-tools util-linux \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 VIPS_CONCURRENCY=1 PATH="/app:$PATH"
WORKDIR /app
COPY catalog.py picker.py thumbnail.sh render-preview example.sh ./
