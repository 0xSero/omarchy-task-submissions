FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && apt-get install -y --no-install-recommends jq procps && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/bin/
COPY migrations/ /app/omarchy/migrations/
COPY stub-bin/omarchy-confirm /usr/local/bin/omarchy-confirm
COPY stub-bin/mock-browser.py /usr/local/lib/mock-browser.py
COPY fixtures/home/ /app/fixtures/home/
RUN chmod 0755 /app/bin/omarchy-migrate /app/omarchy/migrations/1786643346.sh \
      /usr/local/bin/omarchy-confirm /usr/local/lib/mock-browser.py && \
    mkdir -p /usr/local/lib/mock-browsers /home/demo/.local/state/omarchy/migrations && \
    py_bin="$(command -v python3)" && \
    for b in chromium chrome brave vivaldi-bin msedge opera helium; do \
      ln -s "$py_bin" "/usr/local/lib/mock-browsers/$b"; \
    done && \
    cp -r /app/fixtures/home/. /home/demo/ && \
    ln -s omarchy-workstation-01-999999 /home/demo/.config/chromium/SingletonLock && \
    ln -s /tmp/omarchy-stale-chromium/SingletonSocket /home/demo/.config/chromium/SingletonSocket && \
    ln -s 8472910465192837461 /home/demo/.config/chromium/SingletonCookie
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy OMARCHY_HOSTNAME=omarchy-workstation-01 PATH=/app/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
