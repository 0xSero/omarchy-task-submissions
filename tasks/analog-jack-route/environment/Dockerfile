FROM archlinux:base-20261122.0.629543@sha256:375a401bb3c6376b37f40b6dfa25067db37ec78d0b7af67ae6315f43a0184a9d
# Keep Qt at 6.12.0, the version the archived Quickshell was built with.
RUN printf 'Server = https://archive.archlinux.org/repos/2026/11/24/$repo/os/$arch\n' > /etc/pacman.d/mirrorlist \
    && pacman -Syu --noconfirm --needed quickshell python jq patch \
    && pacman -Scc --noconfirm \
    && useradd --create-home desktop
WORKDIR /app
COPY bin/ /app/bin/
COPY shell/ /app/shell/
COPY repro/ /app/repro/
COPY shell.qml /app/shell.qml
COPY PROVENANCE.md /app/PROVENANCE.md
COPY LICENSE.omarchy /app/LICENSE.omarchy
