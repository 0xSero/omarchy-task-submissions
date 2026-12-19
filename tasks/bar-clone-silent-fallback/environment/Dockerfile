FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# Simulated Omarchy 4.6.1 laptop, just after the 4.0.6 -> 4.6.1 update.
# Quickshell needs Wayland and a GPU, so `omarchy-restart-shell` runs a
# headless stand-in (/opt/omarchy-sim) that loads the same QML files, runs
# their JavaScript in node and writes the usual Quickshell log.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*

COPY shell/ /usr/share/omarchy/shell/
COPY sim/qs_sim.py sim/harness.js /opt/omarchy-sim/
COPY sim/omarchy-restart-shell /usr/local/bin/omarchy-restart-shell
COPY home/ /home/demo/
COPY pkgcache/ /tmp/pkgcache/
COPY sim/build_image.py /tmp/build_image.py

RUN python3 /tmp/build_image.py /usr/share/omarchy/shell /tmp/pkgcache/omarchy-4.0.6 \
      /var/cache/pacman/pkg/omarchy-4.0.6-1-x86_64.pkg.tar.xz \
 && rm -rf /tmp/build_image.py /tmp/pkgcache \
 && chmod 0755 /usr/local/bin/omarchy-restart-shell \
 && mkdir -p /run/user/1000 \
 && HOME=/home/demo XDG_RUNTIME_DIR=/run/user/1000 omarchy-restart-shell

ENV HOME=/home/demo XDG_RUNTIME_DIR=/run/user/1000 OMARCHY_PATH=/usr/share/omarchy
WORKDIR /home/demo
