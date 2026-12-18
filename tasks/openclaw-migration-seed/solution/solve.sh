#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/bin/omarchy-migrate
#!/bin/bash

# omarchy:summary=Run pending Omarchy migrations.
# omarchy:args=[--pending|--rearm <migration>]

set -euo pipefail

mode="run"

usage() {
  echo "Usage: omarchy-migrate [--pending | --rearm <migration>]"
}

while (($#)); do
  case "$1" in
    --pending|--check)
      mode="pending"
      shift
      ;;
    --rearm)
      [[ ${2:-} =~ ^[[:alnum:]_.-]+\.sh$ ]] || { usage >&2; exit 1; }
      mode="rearm"
      rearm_name=$2
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

OMARCHY_PATH="${OMARCHY_PATH:-/usr/share/omarchy}"
STATE_DIR="${OMARCHY_MIGRATION_STATE:-$HOME/.local/state/omarchy/migrations}"
MIGRATIONS_DIR="$OMARCHY_PATH/migrations"

DEFERRED_STATUS=75
DEFERRED_DIR="$STATE_DIR/deferred"
PACKAGE_DB="${OMARCHY_PACKAGE_DB:-/var/lib/pacman/local}"

package_db_stamp() {
  [[ -d $PACKAGE_DB && -r $PACKAGE_DB && -x $PACKAGE_DB ]] || return 1
  (
    LC_ALL=C
    shopt -s nullglob
    printf '%s\n' "$PACKAGE_DB"/*/
  ) | sha256sum | cut -d' ' -f1
}

waiting() {
  local stamp
  stamp=$(package_db_stamp) || return 1
  [[ -n $stamp && -f $DEFERRED_DIR/$1 && $(<"$DEFERRED_DIR/$1") == "$stamp" ]]
}

changed_since_deferral() {
  local stamp
  stamp=$(package_db_stamp) || return 1
  [[ -n $stamp && -f $DEFERRED_DIR/$1 && $(<"$DEFERRED_DIR/$1") != "$stamp" ]]
}

migration_entries() {
  [[ -d $MIGRATIONS_DIR ]] || return 0

  local file filename

  for file in "$MIGRATIONS_DIR"/*.sh; do
    [[ -f $file ]] || continue
    filename=$(basename "$file")
    printf '%s\t%s\t%s\n' "$filename" "$file" "$STATE_DIR/$filename"
  done
}

pending_migrations() {
  local name file marker

  while IFS=$'\t' read -r name file marker; do
    [[ -n $name ]] || continue
    if [[ ! -f $marker ]] && ! waiting "$name"; then
      printf '%s\n' "$name"
    fi
  done < <(migration_entries)
}

if [[ $mode == "rearm" ]]; then
  rm -f "$STATE_DIR/$rearm_name"
  mkdir -p "$DEFERRED_DIR"
  package_db_stamp >"$DEFERRED_DIR/$rearm_name" || true
  exit 0
fi

if [[ $mode == "pending" ]]; then
  pending_output=$(pending_migrations)
  if [[ -n $pending_output ]]; then
    printf '%s\n' "$pending_output"
    exit 0
  else
    exit 1
  fi
fi

wait_for_pacman_transaction() {
  local lock_file=/var/lib/pacman/db.lck

  [[ -e $lock_file ]] || return 0
  echo "Waiting for pacman transaction to finish before running Omarchy migrations..."

  for _ in {1..900}; do
    [[ -e $lock_file ]] || return 0
    sleep 1
  done

  echo "Pacman transaction is still running; Omarchy migrations will retry on next login."
  exit 0
}

wait_for_pacman_transaction

mkdir -p "$STATE_DIR"
[[ -d $MIGRATIONS_DIR ]] || exit 0

deferred_now=()

run_migration() {
  local name=$1 file=$2 marker=$3 note status=0

  echo -e "\e[32m\nRunning migration (${name%.sh})\e[0m"
  rm -f "$DEFERRED_DIR/$name"
  note=$(mktemp)
  OMARCHY_PATH="$OMARCHY_PATH" OMARCHY_MIGRATION_DEFER="$note" bash -euo pipefail "$file" 3<&- || status=$?
  if (( status == DEFERRED_STATUS )) && [[ -s $note ]]; then
    rm -f "$note"
    mkdir -p "$DEFERRED_DIR"
    package_db_stamp >"$DEFERRED_DIR/$name" || true
    deferred_now+=("$name"$'\t'"$file"$'\t'"$marker")
    echo -e "\e[33mMigration ${name%.sh} will run again on the next update.\e[0m"
    return 0
  fi
  rm -f "$note"
  (( status == 0 )) || exit "$status"
  mkdir -p "$(dirname "$marker")"
  touch "$marker"
}

while IFS=$'\t' read -r name file marker <&3; do
  [[ -n $name ]] || continue

  if [[ ! -f $marker ]]; then
    run_migration "$name" "$file" "$marker"
  fi
done 3< <(migration_entries)

for entry in "${deferred_now[@]}"; do
  IFS=$'\t' read -r name file marker <<<"$entry"
  if changed_since_deferral "$name"; then
    run_migration "$name" "$file" "$marker"
  fi
done

omarchy-notification-dismiss "Omarchy Migrations" >/dev/null 2>&1 || true
EOF

cat <<'EOF' >/app/omarchy/migrations/1790397381.sh
echo "Retire the OpenClaw move that 4.0.5 shipped too early"
exit 0
EOF

cat <<'EOF' >/app/omarchy/migrations/1792334754.sh
echo "Move OpenClaw to a self-updating install under ~/.openclaw"

omarchy-pkg-present openclaw || exit 0

if [[ ! -r /usr/share/openclaw/install-cli.sh || ! -r /usr/share/openclaw/openclaw.tgz ]]; then
  waiting="OpenClaw moves to ~/.openclaw once the openclaw package that sets it up arrives."
  echo "$waiting"
  echo "$waiting" >"${OMARCHY_MIGRATION_DEFER:-/dev/null}"
  exit 75
fi

omarchy-install-openclaw-cli --now
EOF

chmod 0755 /app/omarchy/bin/omarchy-migrate
bash -n /app/omarchy/bin/omarchy-migrate
bash -n /app/omarchy/migrations/1790397381.sh
bash -n /app/omarchy/migrations/1792334754.sh
