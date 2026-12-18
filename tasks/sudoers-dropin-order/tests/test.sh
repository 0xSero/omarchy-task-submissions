#!/bin/bash
set -u

VERIFIER_DIR=""
cleanup() {
  if [ -n "$VERIFIER_DIR" ]; then
    /bin/rm -rf -- "$VERIFIER_DIR" 2>/dev/null || true
  fi
}
trap cleanup EXIT

/bin/mkdir -p /logs/verifier
/bin/chown root:root /logs/verifier
/bin/chmod 0700 /logs/verifier
/bin/rm -f /logs/verifier/reward.txt
/usr/bin/printf '0\n' > /logs/verifier/reward.txt
/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt

VERIFIER_DIR=$(/usr/bin/mktemp -d /tmp/omarchy-verifier.XXXXXX) || exit 0
/bin/chmod 0700 "$VERIFIER_DIR"
/usr/bin/cp /tests/check.py "$VERIFIER_DIR/check.py" || exit 0
/bin/chmod 0400 "$VERIFIER_DIR/check.py"
/bin/chmod 0700 /tests 2>/dev/null || true

cd /tmp || exit 0
set +e
/usr/bin/env -i \
  PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
  PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
  /usr/local/bin/python3 -I -P -B "$VERIFIER_DIR/check.py"
status=$?
/bin/rm -rf -- "$VERIFIER_DIR"
VERIFIER_DIR=""
if [ "$status" -eq 0 ]; then
  /usr/bin/printf '1\n' > /logs/verifier/reward.txt
else
  /usr/bin/printf '0\n' > /logs/verifier/reward.txt
fi
/bin/chown root:root /logs/verifier/reward.txt 2>/dev/null || true
/bin/chmod 0600 /logs/verifier/reward.txt 2>/dev/null || true
exit 0
