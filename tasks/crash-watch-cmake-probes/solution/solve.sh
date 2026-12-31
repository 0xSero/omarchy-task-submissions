#!/bin/bash
set -eu
cat > /app/bin/omarchy-crash-watch <<'EOF'
#!/bin/bash

# omarchy:summary=Watch for process crashes and OOM kills and notify the user
# omarchy:hidden=true

# systemd-coredump journals every core dump under COREDUMP_MESSAGE_ID with
# structured COREDUMP_* fields. systemd journals systemd-oomd kills under
# OOMD_KILL_MESSAGE_ID and kernel cgroup OOM kills under OOM_KILL_MESSAGE_ID
# with USER_UNIT.
#
# This copy replays journalctl -o json lines from the file given as $1 (or
# stdin) and prints COREDUMP_EXE for each crash that would raise a toast.

set -uo pipefail

# See systemd.journal-fields(7) and systemd/sd-messages.h.
readonly COREDUMP_MESSAGE_ID=fc2e22bc6ee647b6b90729ab34a250b1
readonly OOMD_KILL_MESSAGE_ID=d989611b15e44c9dbf31e3c81256e4ed
readonly OOM_KILL_MESSAGE_ID=fe6faa94e7774663a0da52717891d8ef

# Extended regex of process names never worth announcing.
readonly ignore_pattern=${OMARCHY_CRASH_IGNORE:-}

input=${1:-/dev/stdin}

while IFS= read -r entry || [[ -n $entry ]]; do
  [[ -n $entry ]] || continue

  # A dash for a field that is empty, missing, or non-string (journalctl
  # emits non-UTF-8 values as byte arrays): tab is IFS whitespace, so an
  # empty field collapses into the next delimiter and shifts fields along.
  IFS=$'\t' read -r msg_id uid comm pid exe signal user_unit rt_us cd_us < <(
    jq -r 'def field:
             if type == "string" and . != "" then
               gsub("[\t\r\n]"; "") | if . == "" then "-" else . end
             else "-"
             end;
           [(.MESSAGE_ID | field),
            (._UID | field),
            (.COREDUMP_COMM | field),
            (.COREDUMP_PID | field),
            (.COREDUMP_EXE | field),
            (.COREDUMP_SIGNAL_NAME | field),
            (.USER_UNIT | field),
            (.__REALTIME_TIMESTAMP | field),
            (.COREDUMP_TIMESTAMP | field)] | join("\t")' <<<"$entry" 2>/dev/null
  )

  # Only this user's events; a daemon dying is a sysadmin's problem.
  [[ $uid =~ ^[0-9]+$ ]] || continue
  ((uid == UID)) || continue

  if [[ $msg_id == $OOMD_KILL_MESSAGE_ID || $msg_id == $OOM_KILL_MESSAGE_ID ]]; then
    continue
  fi

  [[ $msg_id == $COREDUMP_MESSAGE_ID ]] || continue

  [[ $pid =~ ^[0-9]+$ ]] || continue

  # CMake handles failed try_run probes itself and continues configuring.
  [[ $exe =~ ^/(.*/)?CMakeFiles/(CMakeScratch/TryCompile-[^/]+|CMakeTmp)/([^/]+/)?cmTC_[[:xdigit:]]{5}$ ]] && continue

  # The toast only offers a diagnosis, so it has nothing to offer until an
  # agent is chosen. Checked per crash, not at startup, so picking one takes
  # effect without restarting this service.
  [[ -n $(omarchy-default-agent) ]] || continue

  # comm is truncated to 15 characters, so prefer the executable's basename.
  name=$comm
  [[ $exe == /* ]] && name=${exe##*/}

  # A process can set its own comm to anything prctl takes, slashes included,
  # and a crash with no recorded executable falls back to it. The mute below
  # turns this name into a path, so keep it one component: a crash must not
  # reach a flag outside crash-ignore/, nor have a diagnosis write one there.
  name=${name##*/}

  # What that leaves is not always a name. "/" leaves nothing, which is no
  # kind of array subscript and no kind of toast; a dot component names a
  # directory rather than a flag, so a mute on it would touch that directory
  # and then never match; and a dash is what the read above puts there when
  # the crash recorded no name at all.
  [[ -n $name && $name != "-" && $name != "." && $name != ".." ]] || name=unknown

  [[ -n $ignore_pattern && $name =~ $ignore_pattern ]] && continue

  # Never announce our own machinery, or it notifies about itself.
  [[ $name == omarchy-crash-* || $name == omarchy-agent-* ]] && continue

  # Muted at the end of a diagnosis, when the user was offered it and said
  # yes. A flag per program rather than one list, so omarchy-crash-mute can
  # lift one without reading, rewriting and re-parsing the rest.
  omarchy-toggle-enabled "crash-ignore/$name" && continue

  printf '%s\n' "$exe"
done < "$input"
EOF
chmod +x /app/bin/omarchy-crash-watch
