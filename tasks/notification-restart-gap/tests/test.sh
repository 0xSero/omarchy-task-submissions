#!/bin/bash
set -u

/bin/mkdir -p /logs/verifier
/bin/chown root:root /logs/verifier
/bin/chmod 0700 /logs/verifier
printf '0\n' > /logs/verifier/reward.txt
/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt

/bin/chmod 0700 /tests 2>/dev/null || true

status=1
VERIFIER_DIR=$(/usr/bin/mktemp -d /tmp/omarchy-verifier.XXXXXX 2>/dev/null) || VERIFIER_DIR=""
if [ -n "$VERIFIER_DIR" ]; then
  /bin/chmod 0700 "$VERIFIER_DIR"
  if /usr/bin/cp /tests/check.py "$VERIFIER_DIR/check.py"; then
    /bin/chmod 0400 "$VERIFIER_DIR/check.py"
    PYTHON=/usr/local/bin/python3
    if [ ! -x "$PYTHON" ]; then
      PYTHON=/usr/bin/python3
    fi
    set +e
    (
      cd /tmp || exit 1
      /usr/bin/env -i \
        PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
        PYTHONSAFEPATH=1 \
        PYTHONDONTWRITEBYTECODE=1 \
        PYTHONNOUSERSITE=1 \
        "$PYTHON" -I -P -B "$VERIFIER_DIR/check.py"
    )
    status=$?
  fi
  /bin/rm -rf "$VERIFIER_DIR"
fi

if [ "$status" -eq 0 ]; then
  printf '1\n' > /logs/verifier/reward.txt
else
  printf '0\n' > /logs/verifier/reward.txt
fi
/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt
