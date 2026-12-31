FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

RUN apt-get update \
 && apt-get install -y --no-install-recommends bash \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY omarchy-setup-hostname /app/bin/omarchy-setup-hostname
COPY uname sudo gum omarchy-i18n /usr/local/bin/

RUN chmod +x /app/bin/omarchy-setup-hostname /usr/local/bin/uname /usr/local/bin/sudo \
        /usr/local/bin/gum /usr/local/bin/omarchy-i18n \
 && mkdir -p /var/lib/omarchy /root/.config/chromium \
        /root/.config/google-chrome /root/.config/microsoft-edge \
        /root/.config/vivaldi /root/.config/BraveSoftware/Brave-Browser \
 && printf '%s\n' my-box > /var/lib/omarchy/hostname \
 && ln -s my-box-4242 /root/.config/chromium/SingletonLock \
 && ln -s my-box-77 /root/.config/BraveSoftware/Brave-Browser/SingletonLock \
 && ln -s my-box-2-9 /root/.config/google-chrome/SingletonLock \
 && ln -s other-host-4242 /root/.config/microsoft-edge/SingletonLock \
 && printf '%s\n' my-box-4242 > /root/.config/vivaldi/SingletonLock

ENV PATH="/app/bin:${PATH}"
ENV HOME="/root"
