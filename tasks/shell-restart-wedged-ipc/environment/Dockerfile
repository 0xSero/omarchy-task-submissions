FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-restart-shell and bin/omarchy-launch-shell are the stock scripts
# from omacom/omarchy at 2b15f18ddcaeb90e3136323418a45061ab0b31bb (base of PR #12983).
RUN apt-get update && apt-get install -y --no-install-recommends jq procps gawk && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY shell/ /app/omarchy/shell/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/.local/state/omarchy/current /run/demo/qs-instances
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy XDG_RUNTIME_DIR=/run/demo PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
