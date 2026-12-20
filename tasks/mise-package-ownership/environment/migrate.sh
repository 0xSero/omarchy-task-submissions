#!/bin/bash
set -euo pipefail
cd /app

mapfile -t packages < <(python -I retire.py packages)
python -I retire.py finish
if (( ${#packages[@]} )); then
  python -I packages.py "${packages[@]}"
fi
