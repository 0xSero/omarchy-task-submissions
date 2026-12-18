FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY files/ /
COPY shell/shelld.py /tmp/shelld.py
# The shell is a compiled program on a real system; ship it without source.
RUN mkdir -p /usr/lib/omarchy-shell \
 && python3 -c "import py_compile; py_compile.compile('/tmp/shelld.py', cfile='/usr/lib/omarchy-shell/shelld.pyc', doraise=True)" \
 && rm /tmp/shelld.py \
 && chmod 755 /usr/bin/omarchy-shell /usr/bin/omarchy-shell-daemon /usr/bin/omarchy-restart-shell /usr/bin/upower /usr/bin/session /usr/local/bin/idle-power-profile
ENV HOME=/root
WORKDIR /root
