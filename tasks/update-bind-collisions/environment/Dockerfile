FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update \
 && apt-get install -y --no-install-recommends lua5.4 \
 && rm -rf /var/lib/apt/lists/*
ENV HOME=/home/demo
COPY omarchy/ /usr/share/omarchy/
COPY home/ /home/demo/
COPY app/ /app/
RUN chmod 755 /app/hypr-sim \
 && ln -s /app/hypr-sim /usr/local/bin/hypr-sim \
 && mkdir -p /home/demo/.config/hypr/scripts /home/demo/.local/bin
WORKDIR /home/demo
