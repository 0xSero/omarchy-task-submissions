FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update \
  && apt-get install -y --no-install-recommends bash coreutils \
  && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/omarchy-v4l2-apply /app/bin/omarchy-v4l2-apply
COPY etc/udev/rules.d/90-omarchy-v4l2-profiles.rules /app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules
COPY etc/omarchy/v4l2-profiles/ /app/etc/omarchy/v4l2-profiles/
RUN chmod 755 /app/bin/omarchy-v4l2-apply \
  && chmod 644 /app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules /app/etc/omarchy/v4l2-profiles/*.conf
