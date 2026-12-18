FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-migrate and migrations/1790397381.sh are the stock files from
# omacom/omarchy at 12a293b0aae73bc2b220c3a0e605d672e7fd1705 (base of PR #14212).
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY migrations/ /app/omarchy/migrations/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/.local/state/omarchy/migrations /var/lib/pacman/local/openclaw-1.0.0-1 /usr/share/openclaw
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
