FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
ENV OMARCHY_PATH=/app \
    PATH=/app/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /app
COPY OMARCHY-LICENSE /app/LICENSE
COPY shell /app/shell
COPY stand-in /app/stand-in
COPY bin /app/bin
RUN chmod 755 /app/bin/omarchy-stand-in \
 && cd /app/bin \
 && for name in pacman omarchy-pkg-present omarchy-pkg-missing omarchy-hw-x86 omarchy-hw-aarch64 \
      omarchy-hw-laptop omarchy-hw-touchpad omarchy-hw-touchscreen omarchy-hw-hybrid-gpu \
      omarchy-hw-dell-xps-haptic-touchpad omarchy-hw-tpm2 omarchy-sudo-docker omarchy-dns \
      omarchy-default-browser; do \
      ln -s omarchy-stand-in "$name"; \
    done
