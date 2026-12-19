#!/bin/bash
set -u

/bin/mkdir -p /logs/verifier
/usr/bin/chown root:root /logs/verifier
/bin/chmod 0700 /logs/verifier
printf '0\n' > /logs/verifier/reward.txt
/usr/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt

verifier_dir=""
status=1
verifier_dir=$(/usr/bin/mktemp -d /tmp/omarchy-verifier.XXXXXX 2>/dev/null) || verifier_dir=""
if [ -n "$verifier_dir" ] &&
  /bin/chmod 0700 "$verifier_dir" &&
  /usr/bin/cp /tests/check.py "$verifier_dir/check.py" &&
  /bin/chmod 0400 "$verifier_dir/check.py"; then
  /bin/chmod 0700 /tests 2>/dev/null || true
  cd /tmp || true
  /usr/bin/env -i PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 /usr/local/bin/python3 -I -P -B "$verifier_dir/check.py"
  status=$?
else
  echo "FAIL: could not stage verifier" >&2
fi
if [ -n "$verifier_dir" ]; then
  /bin/rm -rf "$verifier_dir"
fi

if [ "$status" -eq 0 ]; then
  printf '1\n' > /logs/verifier/reward.txt
else
  printf '0\n' > /logs/verifier/reward.txt
fi
/usr/bin/chown root:root /logs/verifier/reward.txt
/bin/chmod 0600 /logs/verifier/reward.txt
