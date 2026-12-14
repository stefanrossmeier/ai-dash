#!/bin/sh
# Run inside a worker; optional paths allow offline tests with synthetic proc data.
set -eu

cgroup=${1:-/sys/fs/cgroup}
proc=${2:-/proc}

if ! IFS= read -r current < "$cgroup/pids.current" ||
   ! IFS= read -r maximum < "$cgroup/pids.max"; then
  echo "cannot read PID cgroup limits" >&2
  exit 1
fi
for value in "$current" "$maximum"; do
  case "$value" in
    *[!0-9]*|'') echo "invalid or unlimited PID cgroup values" >&2; exit 1 ;;
  esac
done
if [ "$maximum" -le 0 ]; then
  echo "invalid PID cgroup limit: $maximum" >&2
  exit 1
fi

zombies=0
processes=0
for stat_file in "$proc"/[0-9]*/stat; do
  [ -e "$stat_file" ] || continue
  if ! IFS= read -r stat < "$stat_file"; then
    # A process can exit between enumeration and reading its stat file.
    [ ! -e "$stat_file" ] && continue
    echo "cannot read process state: $stat_file" >&2
    exit 1
  fi
  case "$stat" in
    *") "*) state=${stat##*) }; state=${state%% *} ;;
    *) echo "invalid process state: $stat_file" >&2; exit 1 ;;
  esac
  processes=$((processes + 1))
  [ "$state" != Z ] || zombies=$((zombies + 1))
done

if [ "$processes" -eq 0 ]; then
  echo "cannot inspect process states in $proc" >&2
  exit 1
fi
echo "pids=$current/$maximum zombies=$zombies"
if [ "$((current * 5))" -gt "$((maximum * 4))" ] || [ "$zombies" -gt 50 ]; then
  exit 1
fi
