#!/usr/bin/env bash
# Runs the test files at the same time, each in its own temporary folder. The
# speed test runs alone afterwards, so the others cannot slow it down.
cd "$(dirname "$0")/.." || exit 1
status=0
declare -A jobs
for file in tests/test_*.py; do
  name=$(basename "$file" .py)
  [ "$name" = test_speed ] && continue
  python3 -m unittest "tests.$name" >"/tmp/notify-me-$$-$name.log" 2>&1 &
  jobs[$name]=$!
done
for name in "${!jobs[@]}"; do
  log="/tmp/notify-me-$$-$name.log"
  if wait "${jobs[$name]}"; then
    echo "ok    $name: $(grep '^Ran' "$log")"
  else
    status=1
    echo "FAIL  $name"
    cat "$log"
  fi
  rm -f "$log"
done
python3 -m unittest tests.test_speed || status=1
[ "$status" = 0 ] && echo "all passed" || echo "some tests failed"
exit "$status"
