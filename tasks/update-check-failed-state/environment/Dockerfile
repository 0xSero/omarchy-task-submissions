FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
RUN apt-get update \
 && apt-get install -y --no-install-recommends bash nodejs git gawk coreutils \
 && rm -rf /var/lib/apt/lists/*
COPY bin/omarchy-update-available /app/bin/omarchy-update-available
COPY shell/SystemUpdate.qml /app/shell/SystemUpdate.qml
COPY stubs/checkupdates /usr/local/bin/checkupdates
COPY stubs/pacman /usr/local/bin/pacman
COPY stubs/omarchy-done /usr/local/bin/omarchy-done
COPY stubs/git /usr/local/bin/git
COPY state/ /app/state/
ENV OMARCHY_PATH=/usr/share/omarchy
ENV PATH="/usr/local/bin:/app/bin:${PATH}"
RUN chmod +x /app/bin/omarchy-update-available \
    /usr/local/bin/checkupdates \
    /usr/local/bin/pacman \
    /usr/local/bin/omarchy-done \
    /usr/local/bin/git
