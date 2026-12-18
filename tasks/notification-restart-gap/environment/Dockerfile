FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
# jq 1.7+ is required for the upstream NUL-delimited argv serialization; Debian
# bookworm's jq 1.6 truncates at NUL. Fetch one small pinned static binary.
RUN python3 -c "import hashlib, os, urllib.request; u='https://github.com/jqlang/jq/releases/download/jq-1.7.1/jq-linux-amd64'; d=urllib.request.urlopen(u, timeout=60).read(); assert hashlib.sha256(d).hexdigest()=='5942c9b0934e510ee61eb3e30273f1b3fe2590df93933a93d7c58b81d19c8ff5'; open('/usr/local/bin/jq','wb').write(d); os.chmod('/usr/local/bin/jq',0o755)"
COPY --chmod=0755 bin/omarchy-notification-send bin/omarchy-restart-shell bin/omarchy-system-sleep-lock /app/bin/
