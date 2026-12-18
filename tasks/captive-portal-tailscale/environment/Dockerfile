FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && apt-get install -y --no-install-recommends curl jq && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY migrations/ /app/omarchy/migrations/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /app/omarchy/migrations/* /usr/local/bin/* && \
    mkdir -p /home/demo /run/demo /var/run/tailscale
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy XDG_RUNTIME_DIR=/run/demo PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
