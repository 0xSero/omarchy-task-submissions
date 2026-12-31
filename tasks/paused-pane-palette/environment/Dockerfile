FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        golang-go tmux \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV GOPROXY=off CGO_ENABLED=0
COPY go.mod *.go example.py ./
RUN go build -o /tmp/smoke . && rm /tmp/smoke
