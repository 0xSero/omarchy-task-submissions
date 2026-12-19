FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
RUN apt-get update && apt-get install -y --no-install-recommends libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libglib2.0-0 libatomic1 fonts-dejavu-core patch && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir PySide6-Essentials==6.8.3
ENV QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
WORKDIR /app
COPY app/ /app/
