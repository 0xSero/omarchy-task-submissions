#!/bin/bash
set -eu
python3 - "${1:-/app}" <<'PY'
from pathlib import Path
import sys

recipes = Path(sys.argv[1]) / "recipes"
runtime = recipes / "omarchy/PKGBUILD"
text = runtime.read_text()
boot_deps = "  'limine'\n  'limine-mkinitcpio-hook'\n  'limine-snapper-sync'\n"
text = text.replace(boot_deps, "")
text = text.replace("\npackage() {", "\ndepends_x86_64=(\n" + boot_deps + ")\n\npackage() {")
runtime.write_text(text)

settings = recipes / "omarchy-settings/PKGBUILD"
text = settings.read_text()
boot_paths = (
    "  'etc/mkinitcpio.conf.d/omarchy_hooks.conf'\n"
    "  'etc/mkinitcpio.conf.d/thunderbolt_module.conf'\n"
)
text = text.replace(boot_paths, "")
text = text.replace("\npackage() {", """
if [[ $CARCH == x86_64 ]]; then
  backup+=(
""" + boot_paths + """  )
fi

package() {""")
text = text.replace(
    '  cp -a "$srcdir/omarchy/etc/." "$pkgdir/etc/"',
    '''  cp -a "$srcdir/omarchy/etc/." "$pkgdir/etc/"
  if [[ $CARCH == aarch64 ]]; then
    rm -f "$pkgdir/etc/mkinitcpio.conf.d/omarchy_hooks.conf" \
          "$pkgdir/etc/mkinitcpio.conf.d/thunderbolt_module.conf"
  fi''',
)
settings.write_text(text)
PY
