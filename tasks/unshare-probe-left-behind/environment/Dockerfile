FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV OMARCHY_PATH=/app
WORKDIR /app
COPY OMARCHY-LICENSE /app/LICENSE
COPY test /app/test
COPY bin/unshare /usr/bin/unshare
RUN chmod 755 /usr/bin/unshare \
 && chmod -R a+rX /app \
 && useradd --create-home --uid 1000 --shell /bin/bash tester \
 && { grep -q '^tester:' /etc/subuid || echo 'tester:100000:65536' >>/etc/subuid; } \
 && { grep -q '^tester:' /etc/subgid || echo 'tester:100000:65536' >>/etc/subgid; }
