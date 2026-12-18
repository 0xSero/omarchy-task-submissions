FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin/ /app/bin/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/bin/* /usr/local/bin/agy /usr/local/bin/secret-tool && \
    umask 077 && mkdir -p /root/.gemini/antigravity-cli && cd /root/.gemini/antigravity-cli && \
    printf '%s\n' '{"id_token_email":"active@example.test","user_tier":"Pro","access_token":"SECRET_ACCESS_ACTIVE","refresh_token":"SECRET_REFRESH_ACTIVE"}' > antigravity-oauth-token-unified && \
    printf '%s\n' '{"id_token_email":"stale@example.test","user_tier":"Starter","access_token":"SECRET_ACCESS_STALE","refresh_token":"SECRET_REFRESH_STALE"}' > antigravity-oauth-token
