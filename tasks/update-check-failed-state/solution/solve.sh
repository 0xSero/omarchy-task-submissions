#!/bin/bash
set -eu

mkdir -p /app/bin /app/shell

cat > /app/bin/omarchy-update-available <<'EOF'
#!/bin/bash

# omarchy:summary=Check whether Omarchy updates are available.

set -euo pipefail

updates=()

if [[ $OMARCHY_PATH != "/usr/share/omarchy" ]]; then
  upstream=$(git -C "$OMARCHY_PATH" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null || true)
  if [[ -n $upstream ]]; then
    GIT_TERMINAL_PROMPT=0 timeout 10 git -C "$OMARCHY_PATH" fetch --quiet 2>/dev/null || true

    behind=$(git -C "$OMARCHY_PATH" rev-list --count "HEAD..$upstream" 2>/dev/null || echo 0)
    if (( behind > 0 )); then
      commit_label=commits
      (( behind == 1 )) && commit_label=commit
      updates+=("omarchy-dev-checkout $behind new $commit_label on $upstream")
    fi
  fi
fi

package=""
if pacman -Qq omarchy-dev >/dev/null 2>&1; then
  package=omarchy-dev
elif pacman -Qq omarchy >/dev/null 2>&1; then
  package=omarchy
fi

# Until the first omarchy update, any package counts: a machine installed from
# older media needs one even when Omarchy's own package is current.
first_update_done=1
if ! omarchy-done check first-update; then
  first_update_done=0
fi

check_failed=0
if (( ! first_update_done )) || [[ -n $package ]]; then
  check_status=0
  check_output=$(checkupdates --nocolor 2>/dev/null) || check_status=$?

  if (( check_status == 0 )); then
    if (( ! first_update_done )); then
      if [[ -n $check_output ]]; then
        mapfile -t pending <<<"$check_output"
        updates+=("${pending[@]}")
      fi
    else
      update=$(awk -v package="$package" '$1 == package { print; exit }' <<<"$check_output")
      [[ -z $update ]] || updates+=("$update")
    fi
  elif (( check_status != 2 )); then
    check_failed=1
  fi
fi

if (( ${#updates[@]} > 0 )); then
  printf '%s\n' "${updates[@]}"
  exit 0
elif (( check_failed )); then
  echo "Could not check for Omarchy updates" >&2
  exit 2
else
  echo "Omarchy is up to date"
  exit 1
fi
EOF
chmod +x /app/bin/omarchy-update-available

cat > /app/shell/SystemUpdate.qml <<'EOF'
import QtQuick
import Quickshell.Io
import Quickshell.Networking
import qs.Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "omarchy.system-update"

  property bool updateAvailable: false
  // A refresh asked for while a check is running (say, the network coming back
  // during a check that started offline) runs once that check exits.
  property bool refreshPending: false

  function refresh() {
    if (updateProc.running) refreshPending = true
    else updateProc.running = true
  }

  function clear() { updateAvailable = false }

  function runUpdate() {
    if (root.bar) root.bar.run("omarchy-launch-floating-terminal-with-presentation omarchy-update")
  }

  visible: updateAvailable
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  ShellIpc {
    target: "omarchy.system-update"

    function refresh(): void {
      root.broadcast("refresh")
    }

    function clear(): void {
      root.broadcast("clear")
    }
  }

  Process {
    id: updateProc
    command: ["omarchy-update-available"]
    onExited: function(exitCode) {
      if (exitCode === 0) root.updateAvailable = true
      else if (exitCode === 1) root.updateAvailable = false
      if (root.refreshPending) {
        root.refreshPending = false
        Qt.callLater(root.refresh)
      }
    }
  }

  // Recheck as soon as NetworkManager reports full internet connectivity, so a
  // check that ran before Wi-Fi came up doesn't hide the icon for six hours.
  readonly property bool online: Networking.connectivity === NetworkConnectivity.Full
  onOnlineChanged: if (online) root.refresh()

  Timer {
    interval: 21600000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\uf021"
    slotSize: Style.bar.statusSlot
    tooltipText: I18n.t("bar.pendingUpdates")
    onPressed: root.runUpdate()
  }
}
EOF
