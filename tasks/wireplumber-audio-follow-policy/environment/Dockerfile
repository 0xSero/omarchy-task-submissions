FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends lua5.4 \
    && rm -rf /var/lib/apt/lists/*
COPY app /app
