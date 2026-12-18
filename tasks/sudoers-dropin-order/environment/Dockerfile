FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
RUN mkdir -p /app/bin /app/etc/tmpfiles.d /app/default/libalpm/hooks
COPY --chmod=0755 bin/omarchy-sudo-passwordless bin/omarchy-security-functions /app/bin/
COPY --chmod=0644 omarchy-nopasswd-sudo.conf /app/etc/tmpfiles.d/omarchy-nopasswd-sudo.conf
COPY --chmod=0644 default/libalpm/hooks/05-omarchy-passwordless-revoke.hook /app/default/libalpm/hooks/05-omarchy-passwordless-revoke.hook
