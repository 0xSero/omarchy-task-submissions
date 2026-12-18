#!/bin/bash
echo "Check network connectivity against ping.omacom.io"
# Broken: calls reload even when NetworkManager is inactive and swallows errors.
nmcli general reload conf 2>/dev/null || true
