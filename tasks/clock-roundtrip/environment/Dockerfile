FROM ghcr.io/jqlang/jq:1.8.2@sha256:b9c68867e5766576263a222e91db3de422d802069c7af70440e667a95344e486 AS query
FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
COPY --from=query /jq /usr/local/bin/jq
COPY --from=query /COPYING /AUTHORS /usr/share/doc/jq/
WORKDIR /app
COPY bar-get clock.cjs host.cjs presets.json demo.json NOTICE ./
