FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && apt-get install -y --no-install-recommends patch && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bin/ /app/bin/
COPY hooks/ /etc/pacman.d/hooks/
COPY patches/ /etc/omarchy-touch/patches/
COPY tweaks/ /etc/omarchy-touch/tweaks/
COPY demo/ /usr/local/share/demo-pacman/
RUN chmod 755 /app/bin/* /usr/local/share/demo-pacman/demo-pacman && \
    ln -s /usr/local/share/demo-pacman/demo-pacman /usr/local/bin/demo-pacman
ENV PATH=/app/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin:/bin:/sbin
