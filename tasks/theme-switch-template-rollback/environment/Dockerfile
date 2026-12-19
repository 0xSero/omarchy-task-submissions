FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-theme-set, bin/omarchy-theme-set-templates, bin/omarchy-theme-set-glass,
# and bin/omarchy-theme-color are the stock scripts from omacom/omarchy at
# a596c920856f2967d7b41daa30abcb70d8f12493 (base of PR #21295).
RUN apt-get update && apt-get install -y --no-install-recommends jq gawk && rm -rf /var/lib/apt/lists/* && \
    useradd -m -s /bin/bash demo
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY default/ /app/omarchy/default/
COPY themes/ /app/omarchy/themes/
COPY stub-bin/omarchy-theme-stub /usr/local/lib/omarchy-theme-stub
RUN chmod 0755 /app/omarchy/bin/* /usr/local/lib/omarchy-theme-stub && \
    for c in hyprctl owe omarchy-shell omarchy-hook omarchy-i18n omarchy-notification-send \
      omarchy-theme-bg-boot-intro omarchy-theme-bg-cache omarchy-theme-bg-generate \
      omarchy-restart-btop omarchy-restart-helix omarchy-restart-hyprctl omarchy-restart-opencode \
      omarchy-restart-terminal omarchy-theme-set-browser omarchy-theme-set-claude \
      omarchy-theme-set-fcitx5 omarchy-theme-set-foot omarchy-theme-set-gnome \
      omarchy-theme-set-herdr-app omarchy-theme-set-herdr-machines omarchy-theme-set-hermes \
      omarchy-theme-set-hunk omarchy-theme-set-icons omarchy-theme-set-keyboard \
      omarchy-theme-set-obsidian omarchy-theme-set-pi omarchy-theme-set-qt \
      omarchy-theme-set-retroarch omarchy-theme-set-splash omarchy-theme-set-t3code \
      omarchy-theme-set-tiny omarchy-theme-set-tmux omarchy-theme-set-vscode; do \
      ln -s /usr/local/lib/omarchy-theme-stub /usr/local/bin/$c; \
    done && \
    mkdir -p /home/demo/.config/omarchy/themed /home/demo/.local/state/omarchy/current /run/demo && \
    cp -r /app/omarchy/themes/amber /home/demo/.local/state/omarchy/current/theme && \
    printf 'amber\n' >/home/demo/.local/state/omarchy/current/theme.name && \
    ln -s /home/demo/.local/state/omarchy/current/theme/backgrounds/1-sky.webp /home/demo/.local/state/omarchy/current/background && \
    chown -R demo:demo /home/demo /run/demo
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy XDG_RUNTIME_DIR=/run/demo PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
