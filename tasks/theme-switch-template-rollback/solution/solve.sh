#!/bin/bash
set -euo pipefail

cat <<'OMARCHY_THEME_SET_EOF' >/app/omarchy/bin/omarchy-theme-set
#!/bin/bash

# omarchy:summary=Apply an Omarchy theme
# omarchy:args=<theme-name>
# omarchy:complete=omarchy-theme-list --folders
# omarchy:examples=omarchy theme list | omarchy theme set "Tokyo Night"

if [[ -z $1 ]]; then
  echo "Usage: omarchy-theme-set <theme-name>"
  exit 1
fi

CURRENT_THEME_PATH="$HOME/.local/state/omarchy/current/theme"
CURRENT_THEME_NAME_PATH="$HOME/.local/state/omarchy/current/theme.name"
NEXT_THEME_PATH="$HOME/.local/state/omarchy/current/next-theme"
CURRENT_BACKGROUND_LINK="$HOME/.local/state/omarchy/current/background"
THEME_BACKGROUND_STATE_PATH="$HOME/.local/state/omarchy/theme-backgrounds"
BACKGROUND_TRANSITION_CACHE="$HOME/.cache/omarchy/background-transitions"
THEME_SET_LOCK="${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set.lock"
THEME_SET_LOG="$HOME/.local/state/omarchy/theme-set.log"
THEME_RETINT_LOCK="${XDG_RUNTIME_DIR:-/tmp}/omarchy-theme-set-retint.lock"
THEME_GENERATION_PATH="$HOME/.local/state/omarchy/current/theme.generation"
USER_THEMES_PATH="$HOME/.config/omarchy/themes"
OMARCHY_THEMES_PATH="$OMARCHY_PATH/themes"
OMARCHY_PACKAGED_THEMES_PATH="${OMARCHY_PACKAGED_THEMES_PATH:-/usr/share/omarchy/themes}"

# What a theme installed from a git repo may not ship, because these run code.
# Hyprland requires a theme's hyprland.lua at login and Neovim loads its
# neovim.lua at startup, so no .lua from such a theme is staged at all.
# Each terminal config names the program the terminal launches, and vscode.json
# names an extension omarchy-theme-set-vscode installs, a VS Code extension being
# arbitrary JavaScript. Everything else a theme ships is colour and is kept.
#
# Adding a template for another terminal, or for another editor that loads Lua,
# means adding it here. test/shell.d/theme-staging-test.sh fails on a generated
# theme file that is neither denied here nor recorded there as colour-only.
INSTALLED_THEME_DENIED=(alacritty.toml foot.ini ghostty.conf kitty.conf vscode.json)
IGNORED_THEME_FILES=()

FAILED_THEME_COMMANDS=()

# Each command is an Omarchy command on the PATH this one already has, so it
# runs directly rather than through a login shell that rereads the profile.
# A background command would otherwise get /dev/null as stdin, and the browser
# policy asks for a sudo password on stdin when it is a terminal.
run_parallel() {
  local command index
  local -a commands=("$@") pids=()

  for command in "${commands[@]}"; do
    "$command" <&0 8>&- &
    pids+=("$!")
  done

  for index in "${!pids[@]}"; do
    wait "${pids[$index]}" || FAILED_THEME_COMMANDS+=("${commands[$index]}")
  done
}

# A retint that fails leaves one app on the old colours while the rest of the
# desktop moved on. The switch itself still succeeded, so this never changes
# the exit status. Name the command on stderr, and when that is the log a
# detached run writes, in a notification too, since nobody is watching it.
report_failed_theme_commands() {
  local detached="$1"

  (( ${#FAILED_THEME_COMMANDS[@]} > 0 )) || return 0

  echo "Theme retint failed: ${FAILED_THEME_COMMANDS[*]}" >&2
  if [[ $detached == "detached" ]]; then
    omarchy-notification-send -u normal "$(omarchy-i18n theme.notAppliedEverywhere)" \
      "$(omarchy-i18n theme.commandsFailed "${FAILED_THEME_COMMANDS[*]}" "$THEME_SET_LOG")" >/dev/null 2>&1 || true
  fi
}

shell_ipc() {
  timeout 2 omarchy-shell "$@" >/dev/null 2>&1
}

# Wait, at most three seconds, while a shell call answers <pending>.
wait_for_theme_intro() {
  local pending="$1" deadline=$((SECONDS + 3))
  shift
  while (( SECONDS < deadline )) && [[ $(omarchy-shell shell "$@" 2>/dev/null) == "$pending" ]]; do
    sleep 0.02
  done
}

is_video_path() {
  [[ ${1,,} =~ \.(mp4|m4v|mov|webm|mkv|avi)$ ]]
}

snapshot_background_path() {
  local background="$1"
  local name="$2"
  local snapshot extension

  [[ -f $background ]] || return
  is_video_path "$background" && return

  mkdir -p "$BACKGROUND_TRANSITION_CACHE"
  extension=${background##*.}
  snapshot="$BACKGROUND_TRANSITION_CACHE/$name-$$.$extension"
  ln "$background" "$snapshot" 2>/dev/null || cp "$background" "$snapshot"
  echo "$snapshot"
}

snapshot_current_background() {
  local current_background snapshot

  # An interrupted intro is still moving; its final still would flash as a
  # cover. Capture the frame already playing instead, when OWE supports it.
  mkdir -p "$BACKGROUND_TRANSITION_CACHE"
  snapshot="$BACKGROUND_TRANSITION_CACHE/previous-$$.ppm"
  if owe render "$(jq -nc --arg path "$snapshot" '{cmd: "snapshot", path: $path}')" >/dev/null 2>&1; then
    echo "$snapshot"
  else
    current_background=$(readlink -f "$CURRENT_BACKGROUND_LINK" 2>/dev/null || true)
    snapshot_background_path "$current_background" "previous"
  fi
}

theme_background_state_file() {
  local theme="$1"

  [[ -n $theme && ${theme##*/} == $theme && $theme != "." && $theme != ".." ]] || return 1
  printf '%s/%s\n' "$THEME_BACKGROUND_STATE_PATH" "$theme"
}

remember_current_theme_background() {
  local current_background state_file

  state_file=$(theme_background_state_file "$PREVIOUS_THEME_NAME") || return
  current_background=$(readlink -f "$CURRENT_BACKGROUND_LINK" 2>/dev/null || true)
  [[ -f $current_background ]] || return

  mkdir -p "$THEME_BACKGROUND_STATE_PATH"
  printf '%s\n' "$current_background" >"$state_file"
}

background_transition_uses_snapshots() {
  local next_background="$1"
  local current_background

  current_background=$(readlink -f "$CURRENT_BACKGROUND_LINK" 2>/dev/null || true)
  ! is_video_path "$current_background" && ! is_video_path "$next_background"
}

choose_theme_background() {
  local theme_path="${1:-$CURRENT_THEME_PATH}"
  local current_theme_backgrounds="$CURRENT_THEME_PATH/backgrounds"
  local backgrounds=()
  local current_background remembered_background state_file index next_index i

  CHOSEN_THEME_BACKGROUND=""
  mapfile -d '' -t backgrounds < <(
    find -L "$HOME/.config/omarchy/backgrounds/$THEME_NAME/" "$theme_path/backgrounds/" -maxdepth 1 -type f \
      \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.gif' -o -iname '*.bmp' -o -iname '*.webp' \
         -o -iname '*.mp4' -o -iname '*.m4v' -o -iname '*.mov' -o -iname '*.webm' -o -iname '*.mkv' -o -iname '*.avi' \) \
      -print0 2>/dev/null | sort -z
  )

  (( ${#backgrounds[@]} > 0 )) || return 1

  if [[ $PREVIOUS_THEME_NAME == "$THEME_NAME" ]]; then
    current_background=$(readlink "$CURRENT_BACKGROUND_LINK" 2>/dev/null || true)
    if [[ $theme_path != $CURRENT_THEME_PATH && ${current_background%/*} == $current_theme_backgrounds ]]; then
      current_background="$theme_path/backgrounds/${current_background##*/}"
    fi

    index=-1
    for i in "${!backgrounds[@]}"; do
      if [[ ${backgrounds[$i]} == $current_background ]]; then
        index=$i
        break
      fi
    done

    if (( index != -1 )); then
      next_index=$(((index + 1) % ${#backgrounds[@]}))
      CHOSEN_THEME_BACKGROUND="${backgrounds[$next_index]}"
    else
      CHOSEN_THEME_BACKGROUND="${backgrounds[0]}"
    fi
    return
  fi

  state_file=$(theme_background_state_file "$THEME_NAME" 2>/dev/null || true)
  remembered_background=$(cat "$state_file" 2>/dev/null || true)
  if [[ $theme_path != $CURRENT_THEME_PATH && ${remembered_background%/*} == $current_theme_backgrounds ]]; then
    remembered_background="$theme_path/backgrounds/${remembered_background##*/}"
  fi
  if [[ -f $remembered_background ]]; then
    CHOSEN_THEME_BACKGROUND="$remembered_background"
    return
  fi

  CHOSEN_THEME_BACKGROUND="${backgrounds[0]}"
}

choose_staged_theme_background() {
  local next_theme_backgrounds="$NEXT_THEME_PATH/backgrounds"

  choose_theme_background "$NEXT_THEME_PATH" || return 1
  STAGED_THEME_BACKGROUND="$CHOSEN_THEME_BACKGROUND"

  if [[ ${CHOSEN_THEME_BACKGROUND%/*} == $next_theme_backgrounds ]]; then
    CHOSEN_THEME_BACKGROUND="$CURRENT_THEME_PATH/backgrounds/${CHOSEN_THEME_BACKGROUND##*/}"
  fi
}

set_theme_background_link() {
  choose_theme_background || return 1
  ln -nsf "$CHOSEN_THEME_BACKGROUND" "$CURRENT_BACKGROUND_LINK"
}

set_theme_background() {
  local new_background new_background_snapshot theme_id intro_prepared=false

  if [[ -z $CHOSEN_THEME_BACKGROUND || ! -f $CHOSEN_THEME_BACKGROUND ]]; then
    if ! choose_theme_background; then
      omarchy-notification-send "$(omarchy-i18n theme.noBackground)" -t 2000
      shell_ipc shell applyTheme "$colors_payload" "$shell_payload" || true
      return
    fi
  fi

  new_background="$CHOSEN_THEME_BACKGROUND"
  if [[ $THEME_BACKGROUND_COVER == "true" ]]; then
    if [[ -n $INTRO_PREPARE_PID ]] && wait "$INTRO_PREPARE_PID"; then
      intro_prepared=true
    fi
    theme_id=$(stat -Lc '%d:%i' "$CURRENT_THEME_PATH")
    # With its cover up, the shell takes the rest: the new still under the
    # cover, the intro if there is one, the reveal with the new palette, and
    # Hyprland's reload once no video plays, since a reload pauses video.
    if shell_ipc shell prepareThemeIntro "$OLD_BACKGROUND_SNAPSHOT" "$theme_id" "$colors_payload" "$shell_payload"; then
      ln -nsf "$new_background" "$CURRENT_BACKGROUND_LINK"
      # The clip was found in the staged theme, which the swap renamed.
      if shell_ipc shell playThemeIntro "$theme_id" "$new_background" "${THEME_BACKGROUND_INTRO/#$NEXT_THEME_PATH\//$CURRENT_THEME_PATH/}" "$intro_prepared"; then
        THEME_INTRO_TOKEN="$theme_id"
        return
      fi
      # A shell an update could not restart only knows to drop the cover.
      shell_ipc shell finishThemeIntro "$theme_id" || true
    fi
  fi
  new_background_snapshot=""
  if [[ -n $PREPARED_BACKGROUND_SNAPSHOT && $PREPARED_BACKGROUND == "$new_background" ]]; then
    new_background_snapshot="$PREPARED_BACKGROUND_SNAPSHOT"
  else
    [[ -z $PREPARED_BACKGROUND_SNAPSHOT ]] || rm -f "$PREPARED_BACKGROUND_SNAPSHOT"
    if [[ $BACKGROUND_TRANSITION_SNAPSHOTS == "true" ]]; then
      new_background_snapshot=$(snapshot_background_path "$new_background" "next")
    fi
  fi

  if [[ -f $OLD_BACKGROUND_SNAPSHOT && -f $new_background_snapshot ]]; then
    shell_ipc background themeTransition "$OLD_BACKGROUND_SNAPSHOT" "$new_background_snapshot" "$new_background" "$colors_payload" "$shell_payload" || \
      shell_ipc shell applyTheme "$colors_payload" "$shell_payload" || true
    (sleep 3; rm -f "$OLD_BACKGROUND_SNAPSHOT" "$new_background_snapshot") </dev/null >/dev/null 2>&1 9>&- &
  elif [[ -f $new_background_snapshot ]]; then
    shell_ipc background themeTransition "" "$new_background_snapshot" "$new_background" "$colors_payload" "$shell_payload" || \
      shell_ipc shell applyTheme "$colors_payload" "$shell_payload" || true
    (sleep 3; rm -f "$new_background_snapshot") </dev/null >/dev/null 2>&1 9>&- &
  else
    shell_ipc background themeTransition "$OLD_BACKGROUND_SNAPSHOT" "$new_background" "$new_background" "$colors_payload" "$shell_payload" || \
      shell_ipc shell applyTheme "$colors_payload" "$shell_payload" || true
    if [[ -f $OLD_BACKGROUND_SNAPSHOT ]]; then
      (sleep 3; rm -f "$OLD_BACKGROUND_SNAPSHOT") </dev/null >/dev/null 2>&1 9>&- &
    fi
  fi

  ln -nsf "$new_background" "$CURRENT_BACKGROUND_LINK"
}

is_denied_installed_file() {
  local name="$1"
  local denied

  [[ $name == *.lua ]] && return 0

  for denied in "${INSTALLED_THEME_DENIED[@]}"; do
    [[ $name == "$denied" ]] && return 0
  done

  return 1
}

# Themes older than colors.toml still get their palette, but their
# alacritty.toml never reaches the staged theme: an Alacritty config names the
# program the terminal launches.
stage_installed_colors_from_alacritty() {
  local source="$1"
  local scratch

  if [[ -f $NEXT_THEME_PATH/colors.toml ]]; then
    return
  fi

  if [[ ! -f $source/alacritty.toml || -L $source/alacritty.toml ]]; then
    return
  fi

  scratch=$(mktemp -d)
  cp "$source/alacritty.toml" "$scratch/alacritty.toml"
  omarchy-theme-colors-from-alacritty "$scratch"

  if [[ -f $scratch/colors.toml ]]; then
    cp "$scratch/colors.toml" "$NEXT_THEME_PATH/colors.toml"
  fi

  rm -rf "$scratch"
}

# Copies a directory without ever following a symlink: in an installed theme one
# points wherever the theme author chose, which is how a preview.png becomes a
# copy of any file the session can read.
stage_installed_dir() {
  local source="$1"
  local dest="$2"
  local entry name

  mkdir -p "$dest"

  for entry in "$source"/*; do
    [[ -e $entry && ! -L $entry ]] || continue
    name=${entry##*/}

    if [[ -d $entry ]]; then
      stage_installed_dir "$entry" "$dest/$name"
    else
      cp "$entry" "$dest/$name"
    fi
  done
}

# `omarchy theme install` clones into ~/.config/omarchy/themes, so a .git
# directory there means the contents came from a stranger and are held to the
# list above. A directory the user wrote themselves, and a symlink to their own
# working copy, are theirs to fill however they like -- the same distinction
# omarchy-theme-extras draws when it decides which themes it may pull.
theme_came_from_a_repo() {
  local source="$1"

  [[ ! -L $source && -d $source/.git ]]
}

stage_installed_theme() {
  local source="$1"
  local entry name

  [[ -d $source ]] || return 0

  for entry in "$source"/*; do
    [[ -e $entry ]] || continue
    name=${entry##*/}

    if [[ -L $entry ]] || is_denied_installed_file "$name"; then
      case "${name,,}" in
        readme* | license* | changelog* | *.md | *.txt) ;;
        *) IGNORED_THEME_FILES+=("$name") ;;
      esac
    elif [[ -d $entry ]]; then
      stage_installed_dir "$entry" "$NEXT_THEME_PATH/$name"
    else
      cp "$entry" "$NEXT_THEME_PATH/$name"
    fi
  done

  stage_installed_colors_from_alacritty "$source"
}

report_ignored_theme_files() {
  (( ${#IGNORED_THEME_FILES[@]} > 0 )) || return 0

  echo "Ignored in $USER_THEMES_PATH/$THEME_NAME: ${IGNORED_THEME_FILES[*]}" >&2
  echo "A theme installed from a git repo cannot supply Lua, a terminal config, or vscode.json." >&2
}

# A folder of exactly the given name wins, so a hand-made "Walk Handmade Theme" or "Gruvbox" is reachable;
# otherwise the name omarchy-theme-list shows (Tokyo Night) is turned back into its folder (tokyo-night).
THEME_NAME=$(echo "$1" | sed -E 's/<[^>]+>//g')
if [[ ! -d $OMARCHY_THEMES_PATH/$THEME_NAME && ! -d $USER_THEMES_PATH/$THEME_NAME ]]; then
  THEME_NAME=$(echo "$THEME_NAME" | tr '[:upper:]' '[:lower:]' | tr ' ' '-')
fi
THEME_HEADLESS=0
if [[ ${OMARCHY_THEME_HEADLESS:-} == "1" || ${OMARCHY_THEME_OFFLINE:-} == "1" ]]; then
  THEME_HEADLESS=1
fi

if [[ -z $THEME_NAME || $THEME_NAME == .* || $THEME_NAME == */* ]]; then
  echo "Invalid theme name: $1"
  exit 1
fi

if [[ ! -d $OMARCHY_THEMES_PATH/$THEME_NAME ]] && [[ ! -d $USER_THEMES_PATH/$THEME_NAME ]]; then
  echo "Theme '$THEME_NAME' does not exist"
  exit 1
fi

# Serialize theme changes. Theme switching rebuilds a shared next-theme staging
# directory and updates current theme/background symlinks; concurrent calls can
# otherwise race and make one selection appear to be ignored.
exec 9>"$THEME_SET_LOCK"
flock 9

# A current video frame only represents the screen after its opening fade.
# Finish that short reveal before capturing the next outgoing cover.
if [[ $THEME_HEADLESS != "1" && $OMARCHY_THEME_SKIP_BACKGROUND != "1" ]]; then
  wait_for_theme_intro pending themeIntroBusy
fi

PREVIOUS_THEME_NAME=$(cat "$CURRENT_THEME_NAME_PATH" 2>/dev/null || true)
remember_current_theme_background

# Setup clean next theme directory (for atomic theme config swapping)
rm -rf "$NEXT_THEME_PATH"
mkdir -p "$NEXT_THEME_PATH"

# Copy official theme first, then overlay the user's theme on top
cp -r "$OMARCHY_THEMES_PATH/$THEME_NAME/"* "$NEXT_THEME_PATH/" 2>/dev/null
# The stills, intros and loops ship from omarchy-themes-backgrounds,
# omarchy-themes-intros and omarchy-themes-loops into the installed tree, never
# the git checkout, so a dev-linked $OMARCHY_PATH takes them from there.
packaged_backgrounds="$OMARCHY_PACKAGED_THEMES_PATH/$THEME_NAME/backgrounds"
if [[ -d $packaged_backgrounds ]]; then
  mkdir -p "$NEXT_THEME_PATH/backgrounds"
  cp -r --update=none "$packaged_backgrounds/." "$NEXT_THEME_PATH/backgrounds/"
fi

if theme_came_from_a_repo "$USER_THEMES_PATH/$THEME_NAME"; then
  stage_installed_theme "$USER_THEMES_PATH/$THEME_NAME"
  report_ignored_theme_files
else
  cp -r "$USER_THEMES_PATH/$THEME_NAME/"* "$NEXT_THEME_PATH/" 2>/dev/null
fi

# Generate colors.toml from alacritty.toml if theme is missing colors.toml
if [[ ! -f $NEXT_THEME_PATH/colors.toml && -f $NEXT_THEME_PATH/alacritty.toml ]]; then
  omarchy-theme-colors-from-alacritty "$NEXT_THEME_PATH"
fi

# A theme with no backgrounds, its own or the user's, gets one drawn from its colors.
if [[ -z $(find -L "$NEXT_THEME_PATH/backgrounds" "$HOME/.config/omarchy/backgrounds/$THEME_NAME" -maxdepth 1 -type f \
  \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.gif' -o -iname '*.bmp' -o -iname '*.webp' \
     -o -iname '*.mp4' -o -iname '*.m4v' -o -iname '*.mov' -o -iname '*.webm' -o -iname '*.mkv' -o -iname '*.avi' \) \
  -print -quit 2>/dev/null) ]]; then
  omarchy-theme-bg-generate "$NEXT_THEME_PATH" || true
fi

CHOSEN_THEME_BACKGROUND=""
STAGED_THEME_BACKGROUND=""
OLD_BACKGROUND_SNAPSHOT=""
PREPARED_BACKGROUND=""
PREPARED_BACKGROUND_SNAPSHOT=""
BACKGROUND_TRANSITION_SNAPSHOTS=true
THEME_BACKGROUND_INTRO=""
THEME_BACKGROUND_COVER=false
INTRO_PREPARE_PID=""
THEME_INTRO_TOKEN=""
if [[ $THEME_HEADLESS != "1" && $OMARCHY_THEME_SKIP_BACKGROUND != "1" ]]; then
  # Resolve the staged choice while the old theme still exists. Video changes
  # switch directly to the durable path in QML, so neither side needs a copy.
  if choose_staged_theme_background; then
    # Reselecting the current theme cycles its background, which plays that
    # background's intro like any other background change.
    if [[ $PREVIOUS_THEME_NAME != "$THEME_NAME" || $(readlink "$CURRENT_BACKGROUND_LINK") != "$CHOSEN_THEME_BACKGROUND" ]] &&
      [[ ! -f $HOME/.local/state/omarchy/toggles/background-intros-off ]] &&
      [[ $(hyprctl -j getoption animations:enabled 2>/dev/null | jq -r '.bool' 2>/dev/null) == "true" ]]; then
      THEME_BACKGROUND_INTRO=$(omarchy-theme-bg-boot-intro --resolve-only "$STAGED_THEME_BACKGROUND")
    fi
    # An intro still playing hides the shell's background, so an ordinary
    # transition would run unseen and end in a cut. Hold its current frame
    # under the same cover instead and fade that out once OWE hands back.
    if [[ -n $THEME_BACKGROUND_INTRO || $(owe status 2>/dev/null | jq -r '.intro' 2>/dev/null) == "true" ]]; then
      THEME_BACKGROUND_COVER=true
      OLD_BACKGROUND_SNAPSHOT=$(snapshot_current_background)
      if [[ -n $THEME_BACKGROUND_INTRO ]]; then
        # OWE retains the opened clip across the staged directory's rename.
        owe intro-prepare "$THEME_BACKGROUND_INTRO" >/dev/null 2>&1 9>&- &
        INTRO_PREPARE_PID=$!
      fi
      shell_ipc shell prepareThemeIntro "$OLD_BACKGROUND_SNAPSHOT" "$(stat -Lc '%d:%i' "$NEXT_THEME_PATH")" "" "" || true
    elif background_transition_uses_snapshots "$CHOSEN_THEME_BACKGROUND"; then
      OLD_BACKGROUND_SNAPSHOT=$(snapshot_current_background)

      # Hand the shell the next background now, so it decodes while the
      # templates render and the theme swaps in. The staged file is the same
      # inode the swap moves into place, so its snapshot is the final image.
      PREPARED_BACKGROUND="$CHOSEN_THEME_BACKGROUND"
      PREPARED_BACKGROUND_SNAPSHOT=$(snapshot_background_path "$STAGED_THEME_BACKGROUND" "next")
      if [[ -n $PREPARED_BACKGROUND_SNAPSHOT ]]; then
        shell_ipc background prepare "$PREPARED_BACKGROUND_SNAPSHOT" 9>&- &
      fi
    else
      BACKGROUND_TRANSITION_SNAPSHOTS=false
    fi
  fi
fi

# Generate dynamic configs
if ! omarchy-theme-set-templates; then
  if [[ $THEME_BACKGROUND_COVER == "true" ]]; then
    [[ -z $INTRO_PREPARE_PID ]] || wait "$INTRO_PREPARE_PID" 2>/dev/null || true
    shell_ipc shell cancelThemeIntro "$(stat -Lc '%d:%i' "$NEXT_THEME_PATH" 2>/dev/null)" || true
  fi
  [[ -z $OLD_BACKGROUND_SNAPSHOT ]] || rm -f "$OLD_BACKGROUND_SNAPSHOT"
  [[ -z $PREPARED_BACKGROUND_SNAPSHOT ]] || rm -f "$PREPARED_BACKGROUND_SNAPSHOT"
  echo "omarchy-theme-set: theme config generation failed; keeping the current theme." >&2
  exit 1
fi

# Replacing the theme's still can cancel an active OWE intro even before the
# background link changes. Present its cover before replacing either path.
if [[ $THEME_BACKGROUND_COVER == "true" ]]; then
  wait_for_theme_intro loading themeIntroCoverStatus "$(stat -Lc '%d:%i' "$NEXT_THEME_PATH")"
fi

# Swap next theme in as current
rm -rf "$CURRENT_THEME_PATH"
mv "$NEXT_THEME_PATH" "$CURRENT_THEME_PATH"
# Name this switch, so its deferred retints can tell when a later one replaced
# the theme. A directory's inode would do, except that it can be reused.
# A token that could not be written proves nothing either way, so then the
# retints run as if this switch were the latest.
APPLIED_THEME_GENERATION="$$-${EPOCHREALTIME//[!0-9]/}"
if ! printf '%s\n' "$APPLIED_THEME_GENERATION" 2>/dev/null >"$THEME_GENERATION_PATH"; then
  APPLIED_THEME_GENERATION=""
fi

# Store theme name for reference
echo "$THEME_NAME" >"$CURRENT_THEME_NAME_PATH"

# Make the running shell pick up the new palette immediately while the rest of
# the theme hooks run.
colors_payload=$([[ -f $CURRENT_THEME_PATH/colors.toml ]] && base64 -w 0 "$CURRENT_THEME_PATH/colors.toml")
shell_payload=$([[ -f $CURRENT_THEME_PATH/shell.toml ]] && base64 -w 0 "$CURRENT_THEME_PATH/shell.toml")
if [[ $THEME_HEADLESS == "1" ]]; then
  # No shell/session bus exists during ISO chroot finalization, but the first
  # real login still needs a current background symlink for omarchy-shell to
  # render.
  [[ $OMARCHY_THEME_SKIP_BACKGROUND == "1" ]] || set_theme_background_link || true
  # The app retints don't run headless, but the first login should already
  # show Omarchy's app icons in the theme's colors.
  omarchy-theme-set-icons || true
elif [[ $OMARCHY_THEME_SKIP_BACKGROUND == "1" ]]; then
  shell_ipc shell applyTheme "$colors_payload" "$shell_payload" || true
else
  set_theme_background
fi

# The shared staging/current symlinks are updated and the shell has accepted
# the transition. Let another theme selection queue only behind that critical
# section, not behind slower app-retint hooks and selector cache warmups.
flock -u 9

# What the user is looking at: the terminals and the programs drawn inside
# them, Omarchy's app icons in the dock, Tiny's background, plus the window borders when no intro
# is playing. These run as soon as the theme is in place, alongside the
# wallpaper and bar transition, so the dock's icons fade with the palette.
visible_theme_commands=(
  omarchy-theme-set-icons
  omarchy-restart-terminal
  omarchy-theme-set-foot
  omarchy-theme-set-tmux
  omarchy-restart-btop
  omarchy-restart-opencode
  omarchy-restart-helix
  omarchy-theme-set-hunk
  omarchy-theme-set-tiny
)

# Configs other apps read on their next refresh or launch: GTK, the browser
# policy, the boot splash and login screen, editors, agents and the keyboard
# backlight. Nothing on screen waits for these.
other_theme_commands=(
  omarchy-theme-set-gnome
  omarchy-theme-set-qt
  omarchy-theme-set-pi
  omarchy-theme-set-claude
  omarchy-theme-set-hermes
  omarchy-theme-set-t3code
  omarchy-theme-set-herdr-app
  omarchy-theme-set-browser
  omarchy-theme-set-splash
  omarchy-theme-set-vscode
  omarchy-theme-set-obsidian
  omarchy-theme-set-retroarch
  omarchy-theme-set-keyboard
  omarchy-theme-set-fcitx5
)

theme_still_current() {
  [[ -z $APPLIED_THEME_GENERATION ]] && return 0
  [[ $(<"$THEME_GENERATION_PATH") == "$APPLIED_THEME_GENERATION" ]] 2>/dev/null
}

apply_other_theme_commands() {
  local detached="${1:-}"

  # Let an intro's wallpaper and bar finish their reveal before these compete
  # with video decoding and the shell's frame rendering.
  if [[ -n $THEME_INTRO_TOKEN ]]; then
    wait_for_theme_intro pending themeIntroStatus "$THEME_INTRO_TOKEN"
  fi

  # Warm the background selector's thumbnails, which converts images on every
  # core, so it too waits for the reveal. The theme picker keeps its own rows
  # in the shell and refreshes them each time it opens.
  omarchy-theme-bg-cache </dev/null >/dev/null 2>&1 8>&- 9>&- &

  # Quick switches leave several of these batches going, and a retint such as
  # the browser's reads its colour long before it writes it. Run the batches
  # one at a time, and skip the retints of one whose theme was replaced while
  # it waited, so an older theme never lands after a newer one.
  exec 8>"$THEME_RETINT_LOCK"
  flock 8
  local current=false
  if theme_still_current; then
    current=true
  fi

  # The log starts over with each batch that retints, and a superseded one
  # leaves it to the newer batch. An older batch's hook may still be writing to
  # it, so every batch appends rather than writing at its own offset.
  if [[ $detached == "detached" ]]; then
    if [[ $current == "true" ]]; then
      : >"$THEME_SET_LOG"
    fi
    exec 2>>"$THEME_SET_LOG"
  fi
  if [[ $current == "true" ]]; then
    run_parallel "${other_theme_commands[@]}"
  fi
  exec 8>&-

  # Call hook on theme set. The lock is released first: a hook may switch the
  # theme itself, and that switch's batch needs the lock.
  omarchy-hook theme-set "$THEME_NAME" >/dev/null

  # A newer switch replaced this theme during the hook, so its failures say
  # nothing about the apps any more; the newer batch reports its own.
  if theme_still_current; then
    report_failed_theme_commands "$detached"
  fi
}

if [[ $THEME_HEADLESS != "1" ]]; then
  # An intro reloads Hyprland after playback; ordinary theme changes reload it
  # with the terminals.
  if [[ -z $THEME_INTRO_TOKEN ]]; then
    visible_theme_commands+=(omarchy-restart-hyprctl)
  fi
  run_parallel "${visible_theme_commands[@]}"

  # A switch from the theme picker, the menu or a script returns once what is
  # on screen has changed and leaves the rest running behind it, with its
  # output in the log. One typed in a terminal waits for everything, so the
  # browser policy can ask for a sudo password there, and so does a caller
  # that sets OMARCHY_THEME_WAIT=1 because it reads those app configs next.
  if [[ -t 0 || ${OMARCHY_THEME_WAIT:-} == "1" ]]; then
    apply_other_theme_commands
  else
    mkdir -p "${THEME_SET_LOG%/*}"
    apply_other_theme_commands detached </dev/null >/dev/null 2>/dev/null 9>&- &
  fi

  # Mirror the theme to herdr machines. SSH can take a while, so this never holds up the theme change.
  setsid omarchy-theme-set-herdr-machines >>"$HOME/.local/state/omarchy/theme-set-herdr-machines.log" 2>&1 </dev/null &
fi
OMARCHY_THEME_SET_EOF

cat <<'OMARCHY_TEMPLATES_EOF' >/app/omarchy/bin/omarchy-theme-set-templates
#!/bin/bash

# omarchy:summary=Generate themed config files from Omarchy templates
# omarchy:hidden=true

TEMPLATES_DIR="$OMARCHY_PATH/default/themed"
USER_TEMPLATES_DIR="$HOME/.config/omarchy/themed"
NEXT_THEME_DIR="$HOME/.local/state/omarchy/current/next-theme"
COLORS_FILE="$NEXT_THEME_DIR/colors.toml"

# With --icons <theme dir> <out dir> <set dir>, render only the app icon
# templates in set dir, from that theme's colors, into out dir.
# omarchy-theme-set-icons does this after the theme is on screen, so drawing
# icons never holds up a switch.
ICONS_ONLY=false
if [[ ${1:-} == "--icons" ]]; then
  ICONS_ONLY=true
  COLORS_FILE="$2/colors.toml"
  NEXT_THEME_DIR="$3"
  ICON_SET_DIR="$4"
fi

# Theme switching waits on this script before the transition starts, so it
# avoids a process per value: helpers return through REPLY rather than $(...),
# and one awk pass computes the mixes and renders every template.

declare -A THEME_COLORS

MIX_TOKEN_PATTERN='\{\{[[:space:]]*mix(_strip|_rgb)?[[:space:]]+[A-Za-z0-9_]+[[:space:]]+[A-Za-z0-9_]+[[:space:]]+[0-9]+([.][0-9]+)?%?[[:space:]]*\}\}'
GRADIENT_TOKEN_PATTERN='\{\{[[:space:]]*(hypr_gradient|gradient_start|shell_gradient)[[:space:]]+[^}]+[[:space:]]*\}\}'

# Convert hex color to decimal RGB (e.g., "#1e1e2e" -> "30,30,46")
hex_to_rgb() {
  local hex="${1#\#}"
  printf -v REPLY "%d,%d,%d" "0x${hex:0:2}" "0x${hex:2:2}" "0x${hex:4:2}"
}

trim() {
  local value="$1"

  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  REPLY="$value"
}

resolve_theme_ref() {
  local ref="$1"
  local fallback="${2:-}"

  if [[ -n ${THEME_COLORS[$ref]+_} ]]; then
    REPLY="${THEME_COLORS[$ref]}"
  elif [[ -n $fallback && -n ${THEME_COLORS[$fallback]+_} ]]; then
    REPLY="${THEME_COLORS[$fallback]}"
  elif [[ -n $fallback ]]; then
    REPLY="$fallback"
  else
    REPLY="$ref"
  fi
}

resolve_gradient_color() {
  trim "$1"
  if [[ -n ${THEME_COLORS[$REPLY]+_} ]]; then
    REPLY="${THEME_COLORS[$REPLY]}"
  fi
}

parse_gradient() {
  local spec="$1"
  local part
  local -a parts

  GRADIENT_COLORS=()
  GRADIENT_ANGLE=""

  read -ra parts <<<"$spec"
  for part in "${parts[@]}"; do
    [[ -n $part ]] || continue

    if [[ $part =~ ^-?[0-9]+([.][0-9]+)?deg$ ]]; then
      GRADIENT_ANGLE="${part%deg}"
    else
      resolve_gradient_color "$part"
      GRADIENT_COLORS+=("$REPLY")
    fi
  done
}

color_to_shell_hex() {
  local color r g b

  resolve_gradient_color "$1"
  color="$REPLY"

  if [[ $color =~ ^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$ ]]; then
    REPLY="#${color:1:6}"
  elif [[ $color =~ ^[Rr][Gg][Bb][Aa]?\(([0-9A-Fa-f]{6})([0-9A-Fa-f]{2})?\)$ ]]; then
    REPLY="#${BASH_REMATCH[1]}"
  elif [[ $color =~ ^[Rr][Gg][Bb][Aa]?\(([0-9]+),([0-9]+),([0-9]+)(,[0-9.]+)?\)$ ]]; then
    r=${BASH_REMATCH[1]}
    g=${BASH_REMATCH[2]}
    b=${BASH_REMATCH[3]}
    (( r > 255 )) && r=255
    (( g > 255 )) && g=255
    (( b > 255 )) && b=255
    printf -v REPLY "#%02x%02x%02x" "$r" "$g" "$b"
  elif [[ $color =~ ^0x[0-9A-Fa-f]{8}$ ]]; then
    REPLY="#${color:4:6}"
  else
    REPLY="$color"
  fi
}

hypr_gradient_value() {
  local spec index value

  resolve_theme_ref "$1" "${2:-}"
  spec="$REPLY"
  parse_gradient "$spec"

  if (( ${#GRADIENT_COLORS[@]} == 0 )); then
    REPLY="\"$spec\""
  elif (( ${#GRADIENT_COLORS[@]} == 1 )); then
    REPLY="\"${GRADIENT_COLORS[0]}\""
  else
    value='{ colors = {'
    for index in "${!GRADIENT_COLORS[@]}"; do
      (( index > 0 )) && value+=','
      value+=" \"${GRADIENT_COLORS[$index]}\""
    done
    value+=' }'
    [[ -n $GRADIENT_ANGLE ]] && value+=", angle = $GRADIENT_ANGLE"
    REPLY="$value }"
  fi
}

gradient_start_value() {
  local spec

  resolve_theme_ref "$1" "${2:-}"
  spec="$REPLY"
  parse_gradient "$spec"

  if (( ${#GRADIENT_COLORS[@]} == 0 )); then
    color_to_shell_hex "$spec"
  else
    color_to_shell_hex "${GRADIENT_COLORS[0]}"
  fi
}

shell_gradient_value() {
  local spec index value=""

  resolve_theme_ref "$1" "${2:-}"
  spec="$REPLY"
  parse_gradient "$spec"

  if (( ${#GRADIENT_COLORS[@]} == 0 )); then
    REPLY="$spec"
    return
  fi

  for index in "${!GRADIENT_COLORS[@]}"; do
    (( index > 0 )) && value+=" "
    value+="${GRADIENT_COLORS[$index]}"
  done

  [[ -n $GRADIENT_ANGLE ]] && value+=" ${GRADIENT_ANGLE}deg"
  REPLY="$value"
}

# The value table holds token, unit separator, value lines for the renderer to
# substitute. Tokens may contain tabs, so a tab cannot delimit them.
template_table_write_error() {
  echo "omarchy-theme-set-templates: failed to write temporary template data; check available space and quota." >&2
  return 1
}

add_template_value() {
  local key="$1"
  local value="$2"

  if ! printf '{{ %s }}\037%s\n{{ %s_strip }}\037%s\n' "$key" "$value" "$key" "${value#\#}" >>"$value_table"; then
    template_table_write_error
    return 1
  fi

  if [[ $value =~ ^#[0-9A-Fa-f]{6}$ ]]; then
    hex_to_rgb "$value"
    if ! printf '{{ %s_rgb }}\037%s\n' "$key" "$REPLY" >>"$value_table"; then
      template_table_write_error
      return 1
    fi
  fi
}

# A mix of two hex colors goes to the renderer as mix, token, function, start,
# end and amount, split by unit separators, since awk computes it.
add_mix_value() {
  local token="$1"
  local content fn start_key end_key amount start end

  content="${token#\{\{}"
  content="${content%\}\}}"
  read -r fn start_key end_key amount <<<"$content"

  start="${THEME_COLORS[$start_key]:-}"
  end="${THEME_COLORS[$end_key]:-}"

  [[ $start =~ ^#[0-9A-Fa-f]{6}$ && $end =~ ^#[0-9A-Fa-f]{6}$ ]] || return 0
  [[ $fn == "mix" || $fn == "mix_strip" || $fn == "mix_rgb" ]] || return 0

  if ! printf 'mix\037%s\037%s\037%s\037%s\037%s\n' "$token" "$fn" "$start" "$end" "$amount" >>"$mix_table"; then
    template_table_write_error
    return 1
  fi
}

add_gradient_function_value() {
  local token="$1"
  local content fn key fallback

  content="${token#\{\{}"
  content="${content%\}\}}"
  read -r fn key fallback <<<"$content"

  case "$fn" in
    hypr_gradient)
      hypr_gradient_value "$key" "$fallback"
      ;;
    gradient_start)
      gradient_start_value "$key" "$fallback"
      ;;
    shell_gradient)
      shell_gradient_value "$key" "$fallback"
      ;;
    *)
      return
      ;;
  esac

  if ! printf '%s\037%s\n' "$token" "$REPLY" >>"$value_table"; then
    template_table_write_error
    return 1
  fi
}

# Scan every template once for function tokens, instead of a grep per template
# per function family.
add_function_values() {
  local token
  local -A seen=()

  (( ${#template_files[@]} > 0 )) || return 0

  while IFS= read -r token; do
    [[ -n ${seen[$token]:-} ]] && continue
    seen[$token]=1

    if [[ $token =~ ^$MIX_TOKEN_PATTERN$ ]]; then
      add_mix_value "$token" || return 1
    else
      add_gradient_function_value "$token" || return 1
    fi
  done < <(grep -hEo "$MIX_TOKEN_PATTERN|$GRADIENT_TOKEN_PATTERN" "${template_files[@]}" 2>/dev/null || true)
}

strip_shell_section_header() {
  local section="$1"
  local file="$2"

  awk -v section="$section" '
    BEGIN { skipping_header = 0 }
    /^[[:space:]]*\[[^]]+\][[:space:]]*($|#)/ {
      if ($0 ~ "^[[:space:]]*\\[" section "\\][[:space:]]*($|#)") {
        skipping_header = 1
        next
      }
    }
    { print }
  ' "$file"
}

apply_shell_section_override() {
  local override="$1"
  local section tmp body

  [[ -f $NEXT_THEME_DIR/shell.toml ]] || return 0
  [[ -f $override ]] || return 0

  section=$(basename "$override")
  section="${section#shell.}"
  section="${section%.toml}"
  [[ $section =~ ^[A-Za-z0-9_-]+$ ]] || return 0

  tmp=$(mktemp "$NEXT_THEME_DIR/.shell-override.XXXXXX") || return 1
  body=$(mktemp "$NEXT_THEME_DIR/.shell-override-body.XXXXXX") || {
    rm -f "$tmp"
    return 1
  }

  if ! strip_shell_section_header "$section" "$override" >"$body"; then
    rm -f "$tmp" "$body"
    return 1
  fi

  if ! awk -v section="$section" -v body="$body" '
    function emit_override() {
      if (emitted) return
      print "[" section "]"
      while ((getline line < body) > 0) print line
      close(body)
      emitted = 1
    }

    /^[[:space:]]*\[[^]]+\][[:space:]]*($|#)/ {
      if (in_section) {
        emit_override()
        in_section = 0
      }
      if ($0 ~ "^[[:space:]]*\\[" section "\\][[:space:]]*($|#)") {
        in_section = 1
        next
      }
    }

    !in_section { print }

    END {
      if (in_section || !emitted) {
        if (NR > 0) print ""
        emit_override()
      }
    }
  ' "$NEXT_THEME_DIR/shell.toml" >"$tmp"; then
    rm -f "$tmp" "$body"
    echo "omarchy-theme-set-templates: failed to apply shell color override; keeping the staged shell config." >&2
    return 1
  fi

  if ! mv "$tmp" "$NEXT_THEME_DIR/shell.toml"; then
    rm -f "$tmp" "$body"
    echo "omarchy-theme-set-templates: failed to install shell color override." >&2
    return 1
  fi
  rm "$body"
  return 0
}

apply_shell_section_overrides() {
  local override

  shopt -s nullglob
  for override in "$NEXT_THEME_DIR"/shell.*.toml; do
    [[ $(basename "$override") != "shell.toml" ]] || continue
    apply_shell_section_override "$override" || return 1
  done
}

# Substitute every template in one awk process. Each {{ ... }} span is looked
# up whole, as the per-template sed script used to match it. A mix is rounded
# with awk's floating point exactly as before, so no generated color moves.
render_templates() {
  local tpl filename
  local -a pairs=()

  # Process user templates first, then built-in templates (user overrides
  # built-in). Don't overwrite configs the theme already ships.
  for tpl in "${template_files[@]}"; do
    filename=${tpl##*/}
    filename=${filename%.tpl}
    if [[ -f $NEXT_THEME_DIR/$filename || -n ${rendered[$filename]:-} ]]; then
      continue
    fi

    # A removed or renamed user template can leave a dangling symlink behind.
    # Ignore it so the built-in template, if any, can supply the file and a
    # stale user link cannot stop a migration. Keep errors for missing built-in
    # inputs and for read errors from paths that still exist.
    if [[ ! -e $tpl ]]; then
      if [[ $ICONS_ONLY == "false" && $tpl == "$USER_TEMPLATES_DIR/"* ]]; then
        echo "omarchy-theme-set-templates: ignoring missing user template $tpl" >&2
        continue
      fi
      echo "omarchy-theme-set-templates: missing built-in template $tpl." >&2
      return 1
    fi

    if [[ ! -f $NEXT_THEME_DIR/$filename && -z ${rendered[$filename]:-} ]]; then
      rendered[$filename]=1
      pairs+=("$tpl" "$NEXT_THEME_DIR/$filename")
    fi
  done

  (( ${#pairs[@]} > 0 )) || return 0

  awk -v value_table="$value_table" -v mix_table="$mix_table" '
    function hex_value(char) {
      return index("0123456789abcdef", tolower(char)) - 1
    }

    function hex_pair_to_int(hex, idx) {
      return hex_value(substr(hex, idx, 1)) * 16 + hex_value(substr(hex, idx + 1, 1))
    }

    function mix_color(start, end, amount,    start_r, start_g, start_b, end_r, end_g, end_b, red, green, blue) {
      start = substr(start, 2)
      end = substr(end, 2)

      if (amount ~ /%$/) {
        sub(/%$/, "", amount)
        amount = amount / 100
      } else {
        amount += 0
        if (amount > 1) amount = amount / 100
      }

      if (amount < 0) amount = 0
      if (amount > 1) amount = 1

      start_r = hex_pair_to_int(start, 1)
      start_g = hex_pair_to_int(start, 3)
      start_b = hex_pair_to_int(start, 5)
      end_r = hex_pair_to_int(end, 1)
      end_g = hex_pair_to_int(end, 3)
      end_b = hex_pair_to_int(end, 5)

      red = int(start_r * (1 - amount) + end_r * amount + 0.5)
      green = int(start_g * (1 - amount) + end_g * amount + 0.5)
      blue = int(start_b * (1 - amount) + end_b * amount + 0.5)

      return sprintf("#%02x%02x%02x", red, green, blue)
    }

    function render(line,    out, open, span, token) {
      out = ""
      while ((open = index(line, "{{")) > 0) {
        span = index(substr(line, open + 2), "}}")
        if (span == 0) break

        token = substr(line, open, span + 3)
        if (token in values) {
          out = out substr(line, 1, open - 1) values[token]
          line = substr(line, open + length(token))
        } else {
          out = out substr(line, 1, open)
          line = substr(line, open + 1)
        }
      }
      return out line
    }

    function read_error(path) {
      printf "omarchy-theme-set-templates: failed to read %s: %s\n", path, ERRNO > "/dev/stderr"
      exit 1
    }

    BEGIN {
      while ((status = (getline row < value_table)) > 0) {
        sep = index(row, "\037")
        values[substr(row, 1, sep - 1)] = substr(row, sep + 1)
      }
      if (status < 0) read_error(value_table)
      close(value_table)

      while ((status = (getline row < mix_table)) > 0) {
        split(row, field, "\037")
        value = mix_color(field[4], field[5], field[6])
        if (field[3] == "mix_strip") {
          value = substr(value, 2)
        } else if (field[3] == "mix_rgb") {
          value = sprintf("%d,%d,%d", hex_pair_to_int(substr(value, 2), 1), hex_pair_to_int(substr(value, 2), 3), hex_pair_to_int(substr(value, 2), 5))
        }
        values[field[2]] = value
      }
      if (status < 0) read_error(mix_table)
      close(mix_table)

      for (i = 1; i < ARGC; i += 2) {
        template = ARGV[i]
        output = ARGV[i + 1]
        # RT holds the terminator each line was read with, so a template that
        # ends without a newline renders without one, as sed left it.
        while ((status = (getline line < template)) > 0) {
          printf "%s%s", render(line), RT > output
        }
        if (status < 0) read_error(template)
        close(template)
        close(output)
        # A template with no lines still leaves its output file behind.
        printf "" >> output
        close(output)
      }
      exit
    }
  ' "${pairs[@]}"
}

# Only generate dynamic templates for themes with a colors.toml definition
if [[ -f $COLORS_FILE ]]; then
  value_table=$(mktemp "$NEXT_THEME_DIR/.template-values.XXXXXX") || {
    echo "omarchy-theme-set-templates: failed to create temporary template data; check available space and quota." >&2
    exit 1
  }
  mix_table=$(mktemp "$NEXT_THEME_DIR/.template-mixes.XXXXXX") || {
    echo "omarchy-theme-set-templates: failed to create temporary template data; check available space and quota." >&2
    rm -f "$value_table"
    exit 1
  }
  # Turn a file-size limit into a write error the renderer can report instead
  # of letting Bash terminate before it aborts the theme switch.
  trap ':' XFSZ
  declare -A rendered=()

  shopt -s nullglob
  if [[ $ICONS_ONLY == "true" ]]; then
    template_files=()
  else
    template_files=("$USER_TEMPLATES_DIR"/*.tpl "$TEMPLATES_DIR"/*.tpl)
  fi

  # Parsing and alias/fallback resolution (legacy colorN names, derived
  # shades, mode/theme_type) is shared with every other colors.toml consumer.
  while IFS=$'\t' read -r key value; do
    THEME_COLORS[$key]="$value"
  done < <(omarchy-theme-color --file "$COLORS_FILE" --all)

  # The app icons draw from roles derived from the palette, and only render
  # when every role resolved.
  if [[ $ICONS_ONLY == "true" ]]; then
    icon_roles=0
    while IFS=$'\t' read -r key value; do
      THEME_COLORS[$key]="$value"
      (( ++icon_roles ))
    done < <({
      for key in "${!THEME_COLORS[@]}"; do printf '%s\t%s\n' "$key" "${THEME_COLORS[$key]}"; done
      # The keys the theme wrote itself, so its own greys aren't taken for gaps.
      omarchy-theme-color --file "$COLORS_FILE" --raw | sed 's/^/raw_/'
    } | omarchy-theme-icon-palette)

    if (( icon_roles > 0 )); then
      template_files=("$ICON_SET_DIR"/*.svg.tpl)
    fi
  fi

  for key in "${!THEME_COLORS[@]}"; do
    if ! add_template_value "$key" "${THEME_COLORS[$key]}"; then
      rm -f "$value_table" "$mix_table"
      exit 1
    fi
  done

  if ! add_function_values; then
    rm -f "$value_table" "$mix_table"
    exit 1
  fi
  if ! render_templates; then
    echo "omarchy-theme-set-templates: failed to render themed files; check writable space and quota." >&2
    rm -f "$value_table" "$mix_table"
    exit 1
  fi

  rm "$value_table" "$mix_table"
fi

if [[ $ICONS_ONLY != "true" ]]; then
  if ! apply_shell_section_overrides; then
    echo "omarchy-theme-set-templates: failed to apply shell color overrides." >&2
    exit 1
  fi
  omarchy-theme-set-glass "$NEXT_THEME_DIR"
fi
OMARCHY_TEMPLATES_EOF

cat <<'OMARCHY_GLASS_EOF' >/app/omarchy/bin/omarchy-theme-set-glass
#!/bin/bash

# omarchy:summary=Ask terminals and GTK apps for blur behind them while windows are glassy
# omarchy:args=[theme-dir]
# omarchy:hidden=true

# Glassy fades every window, terminals included, with a Hyprland opacity rule.
# Some apps still have to ask for the blur behind them: foot turns compositor
# blur down unless its config asks for it, and GTK asks only under a CSS
# backdrop-filter. Those lines go in each theme file between markers, so
# leaving glassy takes them out again.

THEME_DIR="${1:-$HOME/.local/state/omarchy/current/theme}"
TOGGLES_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/omarchy/toggles/hypr"
GLASSY=false
[[ -f $TOGGLES_DIR/window-glassy.lua ]] && GLASSY=true
status=0
LIVE_THEME_UPDATE=false
(( $# > 0 )) || LIVE_THEME_UPDATE=true

# A literal for a sed address, whose delimiter is /.
regex() {
  sed 's/[][\\.*^$/]/\\&/g' <<<"$1"
}

# A block added to a file that did not end in a newline has to supply one, so
# its begin marker says so, and taking the block out takes that newline back.
# Leaving glassy then gives the file back exactly as it was. Markers come as
# an opening and a closing part, so CSS can wrap them in a comment.
remove_block() {
  local file="$1" open="$2" close="$3"
  local begin end
  # Theme switches wait on this, and a freshly rendered file has no block, so
  # look for one before building its sed addresses.
  [[ -f $file ]] && grep -qF "$open omarchy-glass begin" "$file" || return 0
  begin=$(regex "$open omarchy-glass begin")
  end=$(regex "$open omarchy-glass end$close")

  local added_newline=false
  grep -qxF "$open omarchy-glass begin after a line without a newline$close" "$file" && added_newline=true
  sed --follow-symlinks -i "/^$begin/,/^$end\$/d" "$file" || return 1
  if [[ $added_newline == "true" && -s $file && -z $(tail -c 1 "$file") ]]; then
    truncate -s -1 "$file" || return 1
  fi
}

append_block() {
  local file="$1" open="$2" close="$3" lines="$4" target tmp
  target=$(readlink -m -- "$file") || return 1
  if [[ $LIVE_THEME_UPDATE == "true" && -e $target && ! -w $target ]]; then
    echo "omarchy-theme-set-glass: cannot write $file." >&2
    return 1
  fi

  if [[ $LIVE_THEME_UPDATE == "true" ]]; then
    if [[ -s $file && -n $(tail -c 1 "$file") ]]; then
      printf '\n%s\n%s\n%s\n' "$open omarchy-glass begin after a line without a newline$close" "$lines" "$open omarchy-glass end$close" >>"$file" || return 1
    else
      printf '%s\n%s\n%s\n' "$open omarchy-glass begin$close" "$lines" "$open omarchy-glass end$close" >>"$file" || return 1
    fi
    return 0
  fi

  tmp=$(mktemp "${target}.omarchy-glass.XXXXXX") || return 1
  if [[ -e $target ]] && ! cat -- "$target" >"$tmp"; then
    rm -f -- "$tmp"
    return 1
  fi
  if [[ -s $target && -n $(tail -c 1 "$target") ]]; then
    printf '\n%s\n%s\n%s\n' "$open omarchy-glass begin after a line without a newline$close" "$lines" "$open omarchy-glass end$close" >>"$tmp" || {
      rm -f -- "$tmp"
      return 1
    }
  else
    printf '%s\n%s\n%s\n' "$open omarchy-glass begin$close" "$lines" "$open omarchy-glass end$close" >>"$tmp" || {
      rm -f -- "$tmp"
      return 1
    }
  fi
  if [[ -e $target ]]; then
    chmod --reference="$target" "$tmp" || {
      rm -f -- "$tmp"
      return 1
    }
  else
    chmod 644 "$tmp" || {
      rm -f -- "$tmp"
      return 1
    }
  fi
  if ! mv -- "$tmp" "$target"; then
    rm -f -- "$tmp"
    return 1
  fi
}

# Each setting comes with a pattern for the theme setting it already, which
# keeps the theme's own; an empty pattern always adds it. Lines that belong in
# a section go in under its header. A file that already has the section gets
# them inside it, since TOML refuses a table declared twice; otherwise the
# header comes along with them.
glass() {
  local file="$THEME_DIR/$1" section="$2"
  shift 2
  [[ -f $file ]] || return 0

  remove_block "$file" "#" "" || return 1
  [[ $GLASSY == "true" ]] || return 0

  local lines=""
  while (( $# >= 2 )); do
    if [[ -z $1 ]] || ! grep -qE "$1" "$file"; then
      lines+="${lines:+$'\n'}$2"
    fi
    shift 2
  done
  [[ -n $lines ]] || return 0

  # A header may carry trailing space or a comment.
  local header="^$(regex "$section")[[:space:]]*(#.*)?\$"
  if [[ -n $section ]] && grep -qE "$header" "$file"; then
    local block
    block=$(mktemp) || return 1
    if ! printf '# omarchy-glass begin\n%s\n# omarchy-glass end\n' "$lines" >"$block"; then
      rm -f -- "$block"
      echo "omarchy-theme-set-glass: failed to write section settings for $file." >&2
      return 1
    fi
    sed --follow-symlinks -i -E "0,/$header/{/$header/r $block
}" "$file"
    local result=$?
    rm -f "$block"
    return $result
  fi

  append_block "$file" "#" "" "${section:+$section$'\n'}$lines"
}

if [[ $GLASSY == "true" ]]; then
  glass foot.ini '[colors-dark]' \
    '^[[:space:]]*blur[[:space:]]*=' 'blur=yes' || status=1
  # GTK only asks Hyprland for blur under a CSS backdrop-filter, which Ghostty
  # takes as custom CSS and reloads live; its background-blur speaks only KDE's
  # blur protocol.
  glass ghostty.conf '' \
    '' "gtk-custom-css = $OMARCHY_PATH/default/gtk/glass.css" || status=1

  # Glassy used to give these a see-through background of their own as well,
  # which doubled up with the window fade. Glassing them with no settings takes
  # out a block an earlier glassy left in the current theme.
  for file in alacritty.toml kitty.conf btop.theme; do
    glass "$file" '' || status=1
  done
else
  # When glassy is off, scan all theme files in a single grep rather than
  # forking once per file on every theme switch.
  candidates=()
  for file in foot.ini ghostty.conf alacritty.toml kitty.conf btop.theme; do
    [[ -f $THEME_DIR/$file ]] && candidates+=("$THEME_DIR/$file")
  done
  if (( ${#candidates[@]} > 0 )); then
    while IFS= read -r matched; do
      remove_block "$matched" "#" "" || status=1
    done < <(grep -lF "# omarchy-glass begin" "${candidates[@]}" 2>/dev/null || true)
  fi
fi

# Other GTK apps, such as Nautilus, read the user's gtk.css at launch, so the
# same backdrop blur is imported there. It follows the mode alone, so a theme
# switch, which names the theme it is rendering, leaves it be.
if (( $# == 0 )); then
  gtk_css="${XDG_CONFIG_HOME:-$HOME/.config}/gtk-4.0/gtk.css"
  remove_block "$gtk_css" "/*" " */" || status=1
  if [[ $GLASSY == "true" ]]; then
    { mkdir -p "${gtk_css%/*}" &&
      append_block "$gtk_css" "/*" " */" "@import url(\"file://$OMARCHY_PATH/default/gtk/glass.css\");"; } || status=1
  fi
fi

exit $status
OMARCHY_GLASS_EOF

chmod 0755 /app/omarchy/bin/omarchy-theme-set /app/omarchy/bin/omarchy-theme-set-templates /app/omarchy/bin/omarchy-theme-set-glass
bash -n /app/omarchy/bin/omarchy-theme-set
bash -n /app/omarchy/bin/omarchy-theme-set-templates
bash -n /app/omarchy/bin/omarchy-theme-set-glass
