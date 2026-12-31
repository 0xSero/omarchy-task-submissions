FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pyqt6.qtquick qml6-module-qtquick qml6-module-qtqml-workerscript \
    fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
ENV QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
    QML_DISABLE_DISK_CACHE=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY theme.py ActionTile.qml Shelf.qml preview.py ./
