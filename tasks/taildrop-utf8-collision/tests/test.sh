#!/bin/bash
set -u

# Lock and seed the verifier log location before touching any candidate data.
/bin/mkdir -p /logs/verifier
/bin/chown root:root /logs/verifier
/bin/chmod 0700 /logs/verifier
/bin/rm -f /logs/verifier/reward.txt
printf '0\n' > /logs/verifier/reward.txt
/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt

VERIFIER_DIR=""
status=1

VERIFIER_DIR=$(/usr/bin/mktemp -d /tmp/omarchy-verifier.XXXXXX) || VERIFIER_DIR=""
if [ -n "$VERIFIER_DIR" ]; then
  /bin/chown root:root "$VERIFIER_DIR" 2>/dev/null || true
  /bin/chmod 0700 "$VERIFIER_DIR" 2>/dev/null || true
  /bin/cp /tests/check.py "$VERIFIER_DIR/check.py" 2>/dev/null || true
  /bin/chown root:root "$VERIFIER_DIR/check.py" 2>/dev/null || true
  /bin/chmod 0400 "$VERIFIER_DIR/check.py" 2>/dev/null || true
fi

# Best effort: keep unprivileged candidate code from reading /tests.
/bin/chmod 0700 /tests 2>/dev/null || true

if [ -n "$VERIFIER_DIR" ] && [ -f "$VERIFIER_DIR/check.py" ]; then
  if cd /tmp; then
    set +e
    /usr/bin/env -i \
      PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
      PYTHONSAFEPATH=1 \
      PYTHONDONTWRITEBYTECODE=1 \
      PYTHONNOUSERSITE=1 \
      /usr/local/bin/python3 -I -P -B "$VERIFIER_DIR/check.py"
    status=$?
  fi
fi

if [ -n "$VERIFIER_DIR" ]; then
  /bin/rm -rf "$VERIFIER_DIR" 2>/dev/null || true
fi

if [ "$status" -eq 0 ]; then
  printf '1\n' > /logs/verifier/reward.txt
else
  printf '0\n' > /logs/verifier/reward.txt
fi
/bin/chown root:root /logs/verifier/reward.txt 2>/dev/null || true
/bin/chmod 0600 /logs/verifier/reward.txt 2>/dev/null || true
exit 0
