#!/bin/sh
set -eu
cd /app
sed -i '/property string label:/a\    property bool showLabel: true' BarButton.qml
sed -i '/text: button.label/a\        visible: button.showLabel' BarButton.qml
sed -i 's/label: focused ? "" : String(workspace)/label: String(workspace)\n                showLabel: !focused/' WorkspaceBar.qml
