#!/bin/sh
# Start the Stop hook with the first working Python 3.8+.
# On Windows, python3 is often a Microsoft Store placeholder that doesn't run,
# so each candidate is tried for real (with no stdin) before the hook gets stdin.
here=$(dirname "$0")
for candidate in python3 python "py -3"; do
  if $candidate -c 'import sys; sys.exit(sys.version_info < (3, 8))' </dev/null >/dev/null 2>&1; then
    exec $candidate -I -B -S "$here/stop.py"
  fi
done
echo "done-receipts: no Python 3.8+ found (tried python3, python, py -3), so the check was skipped." >&2
exit 0
