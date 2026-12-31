FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash coreutils gawk grep sed \
    && rm -rf /var/lib/apt/lists/*

COPY bin/omarchy-battery-status /app/bin/omarchy-battery-status
COPY bin/omarchy-sleep-stats /app/bin/omarchy-sleep-stats
COPY stubs/upower /usr/local/bin/upower
COPY stubs/omarchy-i18n /usr/local/bin/omarchy-i18n
COPY fixtures /app/fixtures

RUN chmod 755 /app/bin/omarchy-battery-status /app/bin/omarchy-sleep-stats \
    /usr/local/bin/upower /usr/local/bin/omarchy-i18n
