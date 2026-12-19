FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin/ /app/bin/
COPY lib/ /app/lib/
COPY fixtures/ /app/fixtures/
RUN chmod 0755 /app/bin/omarchy-hook /app/bin/omarchy-hook-upgrade \
    /app/fixtures/sample/reproduce.sh \
    /app/fixtures/sample/hooks/post-update.d/10-notify \
    /app/fixtures/sample/hooks/post-update.d/20-cache
