#!/bin/bash
set -eu
cat > /app/retire.sh <<'TASK_FILE'
#!/bin/bash
set -eu
root=${1:?supply a fixture root}
file="$root/.local/share/applications/slack.desktop"
saved="$file.before-omarchy"
state="$root/.local/state/omarchy/slack"
pending="$state/refresh-pending"

if [[ ! -e $pending ]] && python /app/desktop.py "$file"; then
  if [[ ( -e $saved || -L $saved ) && ! -f $saved ]]; then
    exit 2
  fi
  mkdir -p -- "$state"
  if [[ -f $saved ]]; then
    mv -T -- "$saved" "$file"
  else
    rm -- "$file"
  fi
  touch -- "$pending"
fi

if [[ -e $pending ]]; then
  if ! python /app/index.py "$root"; then
    exit 75
  fi
  rm -- "$pending"
fi
if [[ -d $state ]]; then
  rm -f -- "$state/theme.json" "$state/enabled"
  rmdir --ignore-fail-on-non-empty -- "$state"
fi
TASK_FILE

cat > /app/desktop.py <<'TASK_FILE'
import shlex
import sys
from pathlib import Path


def managed(path):
    if path.is_symlink() or not path.is_file():
        return False
    groups = 0
    main = False
    types = []
    commands = []
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('[') and line.endswith(']'):
            main = line == '[Desktop Entry]'
            groups += int(main)
        elif main:
            key, sep, value = line.partition('=')
            if not sep:
                return False
            key, value = key.strip(), value.strip()
            if key == 'Type':
                types.append(value)
            elif key == 'Hidden' and value == 'true':
                return False
            elif key == 'Exec':
                commands.append(value)
    if groups != 1 or types != ['Application'] or len(commands) != 1:
        return False
    words = shlex.split(commands[0])
    return bool(words) and words[0] in ('omarchy-launch-slack', '/usr/bin/omarchy-launch-slack')


if __name__ == '__main__':
    try:
        match = managed(Path(sys.argv[1]))
    except ValueError:
        match = False
    sys.exit(0 if match else 1)
TASK_FILE
