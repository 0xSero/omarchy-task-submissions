#!/bin/sh
set -eu
mkdir -p /logs/verifier
echo 0 > /logs/verifier/reward.txt
suite=$(mktemp -d)
trap 'rm -rf "$suite"' EXIT
cp /app/BarButton.qml /app/WorkspaceBar.qml /tests/tst_workspace.qml "$suite/"
if QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
    /usr/lib/qt6/bin/qmltestrunner -input "$suite"; then
    echo 1 > /logs/verifier/reward.txt
fi
