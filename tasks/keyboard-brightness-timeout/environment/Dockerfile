FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-brightness-keyboard is the stock script from omacom/omarchy at
# 246f33a2fef66411c990860d88e0823ae83987fc (base of PR #6760).
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/leds/dell::kbd_backlight /home/demo/fixture /home/demo/.local/state/omarchy /run/demo && \
    printf '2\n' >/home/demo/fixture/brightness && \
    printf '2\n' >/home/demo/fixture/max
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy XDG_RUNTIME_DIR=/run/demo OMARCHY_LEDS_PATH=/home/demo/leds BRIGHTNESS_FIXTURE=/home/demo/fixture PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
