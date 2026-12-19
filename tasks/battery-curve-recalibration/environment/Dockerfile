FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*
ENV HOME=/home/omarchy
WORKDIR /app
COPY bin/omarchy-shell /usr/local/bin/omarchy-shell
COPY plugin/ /app/plugin/
COPY data/discharge.csv /app/data/discharge.csv
COPY data/live-discharge.csv /home/omarchy/.local/share/real-battery/discharge.csv
RUN chmod 755 /usr/local/bin/omarchy-shell /app/plugin/recalibrate.py
