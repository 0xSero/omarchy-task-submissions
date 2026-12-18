FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY default/ /app/omarchy/default/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/default/systemd/system-sleep/unmount-fuse /usr/local/bin/* && \
    mkdir -p /home/demo/run-user/1000 && \
    printf 'gvfsd-fuse /run/user/1000/gvfs fuse.gvfsd-fuse rw,nosuid,nodev 0 0\n' >/home/demo/mounts
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
