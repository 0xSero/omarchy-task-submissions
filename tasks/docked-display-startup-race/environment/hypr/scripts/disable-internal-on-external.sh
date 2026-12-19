#!/bin/bash

# Use only the external monitor when one is plugged in at login.

if omarchy-hw-external-monitors; then
  omarchy-hyprland-monitor-internal off
fi
