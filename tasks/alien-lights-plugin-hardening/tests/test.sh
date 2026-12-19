#!/bin/bash
set -u

LOG_DIR=/logs/verifier
REWARD=$LOG_DIR/reward.txt

/bin/mkdir -p "$LOG_DIR"
/bin/chown root:root "$LOG_DIR"
/bin/chmod 0700 "$LOG_DIR"
/bin/echo 0 > "$REWARD"
/bin/chown root:root "$REWARD"
/bin/chmod 0600 "$REWARD"
/bin/chmod 0700 /tests 2>/dev/null || true

status=1
nonce=$(/usr/bin/od -An -N16 -tx1 /dev/urandom | /usr/bin/tr -d ' \n')
VERIFIER_DIR=$(/usr/bin/mktemp -d /tmp/omarchy-verifier.XXXXXX) || VERIFIER_DIR=""
if [ -n "$VERIFIER_DIR" ]; then
  if /bin/chmod 0700 "$VERIFIER_DIR" \
     && /usr/bin/cp /tests/check.py "$VERIFIER_DIR/check.py" \
     && /bin/chmod 0400 "$VERIFIER_DIR/check.py"; then
    if cd /tmp; then
      /usr/bin/env -i \
        PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
        PYTHONSAFEPATH=1 \
        PYTHONDONTWRITEBYTECODE=1 \
        PYTHONNOUSERSITE=1 \
        OMARCHY_VERIFIER_NONCE="$nonce" \
        /usr/local/bin/python3 -I -P -B "$VERIFIER_DIR/check.py" >"$VERIFIER_DIR/output" 2>&1
      status=$?
      /bin/cat "$VERIFIER_DIR/output"
      if [ "$status" -eq 0 ] \
         && ! /usr/bin/grep -Fxq "OMARCHY_VERIFIER_NONCE=$nonce" "$VERIFIER_DIR/output"; then
        status=1
      fi
    fi
  fi
  /bin/rm -rf "$VERIFIER_DIR"
fi

if [ "$status" -eq 0 ]; then
  /bin/echo 1 > "$REWARD"
else
  /bin/echo 0 > "$REWARD"
fi
/bin/chown root:root "$REWARD"
/bin/chmod 0600 "$REWARD"
