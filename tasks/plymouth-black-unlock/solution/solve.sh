#!/bin/bash
set -euo pipefail

# omarchy-settings owns /usr/share/plymouth/themes/omarchy since 4.5, so any
# recolor there is overwritten on update. Keep our own theme, rebuilt from the
# packaged template every time the package changes, and point plymouthd.conf
# at it (plymouthd.conf is a pacman backup file, so our edit survives).
cat > /usr/local/bin/plymouth-black <<'SCRIPT'
#!/bin/bash
set -euo pipefail
src=/usr/share/omarchy/default/plymouth
dst=/usr/share/plymouth/themes/omarchy-black
rm -rf "$dst"
mkdir -p "$dst"
cp "$src"/*.png "$dst"/
sed -E \
  -e 's/^Window\.SetBackground(Top|Bottom)Color\(.*\);/Window.SetBackground\1Color(0.000, 0.000, 0.000);/' \
  -e 's/^prompt_text_color = \[.*\];/prompt_text_color = [0.745, 0.745, 0.745];/' \
  "$src/omarchy.script" > "$dst/omarchy-black.script"
sed -E \
  -e 's#^Name=.*#Name=Omarchy black#' \
  -e "s#^ImageDir=.*#ImageDir=$dst#" \
  -e "s#^ScriptFile=.*#ScriptFile=$dst/omarchy-black.script#" \
  "$src/omarchy.plymouth" > "$dst/omarchy-black.plymouth"
sed -i -E 's/^Theme=.*/Theme=omarchy-black/' /etc/plymouth/plymouthd.conf
if [[ ${1:-} == --rebuild ]]; then
  mkinitcpio -P
fi
SCRIPT
chmod 755 /usr/local/bin/plymouth-black

# Runs before 90-mkinitcpio-install.hook, which then builds the new theme in.
mkdir -p /etc/pacman.d/hooks
cat > /etc/pacman.d/hooks/89-plymouth-black.hook <<'HOOK'
[Trigger]
Type = Path
Operation = Install
Operation = Upgrade
Target = usr/share/omarchy/default/plymouth/*
Target = usr/share/plymouth/themes/omarchy/*
Target = etc/plymouth/plymouthd.conf

[Action]
Description = Keeping the black unlock screen...
When = PostTransaction
Exec = /usr/local/bin/plymouth-black
HOOK

/usr/local/bin/plymouth-black --rebuild
