FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash jq \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY bin/omarchy-crash-watch /app/bin/omarchy-crash-watch
COPY bin/omarchy-default-agent /usr/local/bin/omarchy-default-agent
COPY bin/omarchy-toggle-enabled /usr/local/bin/omarchy-toggle-enabled
COPY events/cmake-configure.jsonl /app/events/cmake-configure.jsonl
RUN chmod +x /app/bin/omarchy-crash-watch \
    /usr/local/bin/omarchy-default-agent \
    /usr/local/bin/omarchy-toggle-enabled
